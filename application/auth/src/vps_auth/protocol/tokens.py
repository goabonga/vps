# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The signed tokens: what they say, and how they are checked.

The signature and the format are the ones of PyJWT and cryptography. One algorithm signs
everything, RS256, that every provider must have (OpenID Connect Core, 15.1) and that every
API must accept (RFC 9068, 4). It is written here, and never read in a token.
"""

import base64
import hashlib
import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey, RSAPublicKey

ALGORITHM = "RS256"
KEY_SIZE = 3072
# RFC 9068, 2.1 and OpenID Connect Back-Channel Logout, 2.4: each kind of token has its type,
# so that none is taken for another.
ACCESS = "at+jwt"
IDENTITY = "JWT"
LOGOUT = "logout+jwt"
LOGOUT_EVENT = "http://schemas.openid.net/event/backchannel-logout"
ACCESS_LASTS = 300
IDENTITY_LASTS = 300
LOGOUT_LASTS = 120
LONGEST = 8192


class InvalidToken(Exception):
    """A token that this server did not sign, or that is not worth anything any more."""


def encode_number(number: int) -> str:
    """RFC 7518, 2: base64url of the big-endian bytes."""
    content = number.to_bytes((number.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(content).rstrip(b"=").decode("ascii")


def public_members(key: RSAPublicKey) -> dict[str, str]:
    numbers = key.public_numbers()
    return {"e": encode_number(numbers.e), "kty": "RSA", "n": encode_number(numbers.n)}


def thumbprint(key: RSAPublicKey) -> str:
    """The name of a key, which comes from the key itself (RFC 7638, 3)."""
    content = json.dumps(public_members(key), sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(content.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


@dataclass(frozen=True)
class SigningKey:
    private: RSAPrivateKey = field(repr=False)

    @classmethod
    def generate(cls) -> "SigningKey":
        return cls(rsa.generate_private_key(public_exponent=65537, key_size=KEY_SIZE))

    @property
    def id(self) -> str:
        return thumbprint(self.private.public_key())


def jwks(keys: Collection[RSAPublicKey]) -> dict[str, list[dict[str, str]]]:
    """The public keys (RFC 7517, 5). They only sign, and only with one algorithm."""
    return {
        "keys": [
            {
                **public_members(key),
                "kid": thumbprint(key),
                "use": "sig",
                "alg": ALGORITHM,
            }
            for key in keys
        ]
    }


# RFC 8176: the person proved who they are in more than one way.
MULTIPLE = "mfa"
# What "acr" can say, and what an application can ask by acr_values.
CLASSES = (MULTIPLE, "pwd")


def class_of(methods: Collection[str]) -> str:
    return MULTIPLE if MULTIPLE in methods else "pwd"


class Issuer:
    """Signs with one key, and accepts the signatures of the ones that are published."""

    def __init__(
        self, issuer: str, current: SigningKey, published: Collection[RSAPublicKey]
    ) -> None:
        self.issuer = issuer
        self.current = current
        self.published = {thumbprint(key): key for key in published}

    def sign(self, claims: Mapping[str, Any], kind: str) -> str:
        headers = {"typ": kind, "kid": self.current.id}
        content = {**claims, "iss": self.issuer}
        return jwt.encode(
            content, self.current.private, algorithm=ALGORITHM, headers=headers
        )

    def read(
        self, token: str, kind: str, now: int, expired: bool = False
    ) -> dict[str, Any]:
        """The claims of a token of this kind that this server signed.

        expired accepts one whose time is over, for id_token_hint only.
        """
        if len(token) > LONGEST:
            raise InvalidToken("too long")
        try:
            header = jwt.get_unverified_header(token)
            key = self.published.get(str(header.get("kid")))
            if key is None or header.get("typ") != kind:
                raise InvalidToken("another key, or another kind of token")
            # The key is an object, that cannot be taken for the secret of an HMAC, and the
            # only algorithm is ours. The time is checked below, on the clock of the caller.
            claims: dict[str, Any] = jwt.decode(
                token,
                key,
                algorithms=[ALGORITHM],
                issuer=self.issuer,
                options={
                    "require": ["iss", "exp", "iat", "sub", "aud"],
                    "verify_aud": False,
                    "verify_exp": False,
                    "verify_iat": False,
                },
            )
        except (jwt.PyJWTError, ValueError, TypeError) as error:
            raise InvalidToken("not signed here") from error
        if not isinstance(claims["exp"], int) or isinstance(claims["exp"], bool):
            raise InvalidToken("exp is not a number")
        if not expired and now >= claims["exp"]:
            raise InvalidToken("expired")
        return claims

    def access_token(
        self,
        *,
        subject: str,
        client_id: str,
        audiences: Collection[str],
        scopes: Collection[str],
        grant: str,
        identifier: str,
        now: int,
    ) -> str:
        """RFC 9068, 2.2. Without a service that accepts it, it only opens /userinfo.

        grant is what a revocation removes: introspection looks for it. The roles are not
        there: every service that receives the token would read the ones of the others.
        """
        claims = {
            "sub": subject,
            "client_id": client_id,
            "aud": [self.issuer, *audiences],
            "scope": " ".join(sorted(scopes)),
            "iat": now,
            "exp": now + ACCESS_LASTS,
            "jti": identifier,
            "grant": grant,
        }
        return self.sign(claims, ACCESS)

    def id_token(
        self,
        *,
        subject: str,
        client_id: str,
        session: str,
        authenticated_at: int,
        methods: Collection[str],
        now: int,
        nonce: str | None = None,
    ) -> str:
        """OpenID Connect Core, 2. auth_time is always there, so max_age can be checked.

        The email and the roles are on /userinfo, where they are the ones of now (5.4).
        """
        content: dict[str, Any] = {
            "sub": subject,
            "aud": client_id,
            "sid": session,
            "auth_time": authenticated_at,
            "amr": sorted(methods),
            "acr": class_of(methods),
            "iat": now,
            "exp": now + IDENTITY_LASTS,
        }
        if nonce is not None:
            content["nonce"] = nonce
        return self.sign(content, IDENTITY)

    def logout_token(
        self, *, subject: str, client_id: str, session: str, identifier: str, now: int
    ) -> str:
        """OpenID Connect Back-Channel Logout, 2.4. It must not have a nonce."""
        claims = {
            "sub": subject,
            "aud": client_id,
            "sid": session,
            "iat": now,
            "exp": now + LOGOUT_LASTS,
            "jti": identifier,
            "events": {LOGOUT_EVENT: {}},
        }
        return self.sign(claims, LOGOUT)


def claims_of(
    scopes: Collection[str], email: str, roles: Collection[str]
) -> dict[str, Any]:
    """What each scope tells about a user (OpenID Connect Core, 5.4)."""
    claims: dict[str, Any] = {}
    if "email" in scopes:
        # An account only exists once its address was verified.
        claims |= {"email": email, "email_verified": True}
    if "roles" in scopes:
        claims["roles"] = sorted(roles)
    return claims
