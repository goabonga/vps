# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What this server asks the accounts, and how it checks what they signed."""

import asyncio
import base64
import hashlib
import logging
import secrets
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, urlencode

import httpx
import jwt

from vps_ssr.sign_in import Invalid, Unavailable
from vps_ssr.sign_in.settings import SignInSettings

logger = logging.getLogger("uvicorn.error")
# Seconds, for a whole answer.
TIMEOUT = 5.0
# The accounts check a password slowly on purpose, and a few at the same time.
TYPED_LASTS = 15.0
# The codes that are exchanged at the same time: anybody can bring a false one, and the
# renewals must not wait behind them.
EXCHANGES = 4
# The keys are asked again after this time, so that one that leaked stops being accepted. And
# for a name that is not known, but not more often than the second one: anybody can send it.
KEYS_LAST, KEYS_AGAIN = 300.0, 10.0
LEEWAY = 10
LONGEST_TOKEN = 8192
IDENTITY, LOGOUT = "JWT", "logout+jwt"
LOGOUT_EVENT = "http://schemas.openid.net/event/backchannel-logout"
SCOPE = "openid roles"
# To a person who types on our page. 401 is about our secret, and 5xx about the accounts.
ANSWERS = {200, 400, 403, 429}


class Refused(Exception):
    """The accounts said no: the code or the token is worth nothing."""


class Unsure(Exception):
    """Nobody knows whether the accounts used what was sent."""


@dataclass(frozen=True)
class Tokens:
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    lasts: int
    id_token: str = field(repr=False)


def challenge_of(verifier: str) -> str:
    """RFC 7636, 4.2."""
    hashed = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(hashed).rstrip(b"=").decode("ascii")


def read_tokens(content: object) -> Tokens:
    """RFC 6749, 5.1. An answer without one of them is of no use here."""
    if not isinstance(content, dict):
        raise Unsure("not an object")
    texts = [
        content.get(name) for name in ("access_token", "refresh_token", "id_token")
    ]
    lasts = content.get("expires_in")
    if str(content.get("token_type")).lower() != "bearer" or type(lasts) is not int:
        raise Unsure("not a bearer token")
    if not all(
        isinstance(text, str) and 0 < len(text) <= LONGEST_TOKEN for text in texts
    ):
        raise Unsure("a token is missing")
    access, refresh, identity = map(str, texts)
    return Tokens(access, refresh, lasts, identity)


class Provider:
    def __init__(
        self,
        settings: SignInSettings,
        client: httpx.AsyncClient,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.settings, self.client, self.clock = settings, client, clock
        self.exchanges = asyncio.Semaphore(EXCHANGES)
        self.reading = asyncio.Lock()
        self.keys: dict[str, jwt.PyJWK] = {}
        self.keys_at = self.tried_at = float("-inf")

    def authorization(self, state: str, nonce: str, verifier: str) -> str:
        """Where the browser goes (OpenID Connect Core, 3.1.2.1)."""
        values = {
            "response_type": "code",
            "client_id": self.settings.client,
            "redirect_uri": f"{self.settings.address}/sign-in/back",
            "scope": SCOPE,
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge_of(verifier),
            "code_challenge_method": "S256",
        }
        return f"{self.settings.issuer}/authorize?{urlencode(values, quote_via=quote)}"

    def end_of_session(self) -> str:
        """Where the browser goes to sign out of the accounts, which ask first.

        They would not ask with an ID token. But it would be in an address.
        """
        values = {
            "client_id": self.settings.client,
            "post_logout_redirect_uri": f"{self.settings.address}/",
        }
        return f"{self.settings.issuer}/logout?{urlencode(values, quote_via=quote)}"

    def challenged(self, nonce: str, verifier: str) -> dict[str, str]:
        """The same request, for a sign-in on our page: nobody is sent anywhere."""
        return {
            "response_type": "code",
            "scope": SCOPE,
            "nonce": nonce,
            "code_challenge": challenge_of(verifier),
            "code_challenge_method": "S256",
        }

    async def challenge(
        self, path: str, values: Mapping[str, str]
    ) -> tuple[int, dict[str, Any]]:
        """What the accounts say of what somebody typed (OAuth 2.0 for First-Party
        Applications, 5). An error of theirs is an answer, but for the ones about us."""
        try:
            place = f"/authorize-challenge{path}"
            answer = await self.call(place, values, TYPED_LASTS)
            content = answer.json()
        except (Unsure, ValueError) as error:
            raise Unavailable("the accounts: no answer") from error
        if answer.status_code not in ANSWERS or not isinstance(content, dict):
            raise Unavailable(f"the accounts: status {answer.status_code}")
        return answer.status_code, content

    async def exchange(
        self, code: str, verifier: str, redirected: bool = True
    ) -> Tokens:
        """redirected: the browser brought the code. Otherwise no address goes with it."""
        back = {"redirect_uri": f"{self.settings.address}/sign-in/back"}
        try:
            async with asyncio.timeout(TIMEOUT):
                await self.exchanges.acquire()
        except TimeoutError as error:
            raise Unavailable("too many sign-ins at the same time") from error
        try:
            return await self.tokens(
                grant_type="authorization_code",
                code=code,
                code_verifier=verifier,
                **(back if redirected else {}),
            )
        except Unsure as error:
            raise Unavailable(f"the accounts: {error}") from error
        finally:
            self.exchanges.release()

    async def renew(self, refresh_token: str) -> Tokens:
        """Unavailable: the token was not used. Unsure: it may have been."""
        return await self.tokens(
            grant_type="refresh_token", refresh_token=refresh_token
        )

    async def tokens(self, **values: str) -> Tokens:
        answer = await self.call("/token", values)
        if answer.status_code == 200:
            try:
                return read_tokens(answer.json())
            except ValueError as error:
                raise Unsure("not an answer") from error
        if answer.status_code == 400:
            raise Refused
        if answer.status_code in {401, 429, 503}:
            # Refused before anything was read. 401: the secret is not the one they know.
            raise Unavailable(f"the accounts: status {answer.status_code}")
        raise Unsure(f"status {answer.status_code}")

    async def revoke(self, token: str) -> None:
        """Tells the accounts that these tokens are over (RFC 7009). They end by themselves
        in any case: a failure is only written."""
        try:
            answer = await self.call("/revoke", {"token": token})
            why = "" if answer.status_code == 200 else f"status {answer.status_code}"
        except (Unavailable, Unsure) as error:
            why = str(error)
        if why:
            logger.warning("the tokens were not given back: %s", why)

    async def call(
        self, path: str, values: Mapping[str, str], lasts: float = TIMEOUT
    ) -> httpx.Response:
        try:
            secret = self.settings.secret_file.read_text().strip()
        except (OSError, ValueError) as error:
            raise Unavailable("the secret of this client cannot be read") from error
        url, pair = f"{self.settings.issuer}{path}", (self.settings.client, secret)
        try:
            async with asyncio.timeout(lasts):
                return await self.client.post(url, data=values, auth=pair)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as error:
            # Nothing was sent.
            raise Unavailable(f"the accounts: {type(error).__name__}") from error
        except (httpx.HTTPError, TimeoutError) as error:
            raise Unsure(type(error).__name__) from error

    async def key(self, name: str) -> jwt.PyJWK:
        async with self.reading:
            now = self.clock()
            old = now - self.keys_at > KEYS_LAST
            if (old or name not in self.keys) and now - self.tried_at > KEYS_AGAIN:
                self.tried_at = now
                self.keys = await self.read_keys()
                self.keys_at = now
            elif old:
                raise Unavailable("the keys of the accounts cannot be read")
        if name not in self.keys:
            raise Invalid("signed by another key")
        return self.keys[name]

    async def read_keys(self) -> dict[str, jwt.PyJWK]:
        try:
            async with asyncio.timeout(TIMEOUT):
                answer = await self.client.get(f"{self.settings.issuer}/jwks.json")
            answer.raise_for_status()
            found = jwt.PyJWKSet.from_dict(answer.json()).keys
        except (httpx.HTTPError, TimeoutError, ValueError, jwt.PyJWTError) as error:
            raise Unavailable(f"the keys: {type(error).__name__}") from error
        return {str(one.key_id): one for one in found if one.key_type == "RSA"}

    async def read(self, token: str, kind: str, *more: str) -> dict[str, Any]:
        """The claims of a token that the accounts signed for this client.

        Its type says what it is: none is taken for another. The algorithm is ours, and is
        never the one that the token asks for.
        """
        if len(token) > LONGEST_TOKEN:
            raise Invalid("too long")
        try:
            header = jwt.get_unverified_header(token)
            if header.get("typ") != kind:
                raise Invalid("another kind of token")
            claims: dict[str, Any] = jwt.decode(
                token,
                await self.key(str(header.get("kid"))),
                algorithms=["RS256"],
                issuer=self.settings.issuer,
                audience=self.settings.client,
                leeway=LEEWAY,
                options={
                    "require": ["iss", "aud", "exp", "iat", "sub", "sid", *more],
                    "strict_aud": True,
                },
            )
        except (jwt.PyJWTError, ValueError, TypeError) as error:
            raise Invalid(type(error).__name__) from error
        if not all(
            isinstance(claims[name], str) and claims[name] for name in ("sub", "sid")
        ):
            raise Invalid("it names nobody")
        return claims

    async def read_identity(self, token: str, nonce: str) -> dict[str, Any]:
        """OpenID Connect Core, 3.1.3.7."""
        claims = await self.read(token, IDENTITY, "nonce")
        if not isinstance(claims["nonce"], str) or not secrets.compare_digest(
            claims["nonce"].encode(), nonce.encode()
        ):
            raise Invalid("for another sign-in")
        return claims

    async def read_logout(self, token: str) -> dict[str, Any]:
        """OpenID Connect Back-Channel Logout, 2.6. The caller checks that it is new."""
        claims = await self.read(token, LOGOUT, "jti", "events")
        events = claims["events"]
        if not isinstance(events, dict) or not isinstance(
            events.get(LOGOUT_EVENT), dict
        ):
            raise Invalid("not about the end of a session")
        if "nonce" in claims:
            raise Invalid("a logout token has no nonce")
        if not isinstance(claims["jti"], str) or not claims["jti"]:
            raise Invalid("it has no name")
        return claims
