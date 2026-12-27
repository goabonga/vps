# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Who calls: the accounts (application/auth) are asked about the token of each request.

Nothing is kept: a sign-out, or a role that was taken away, counts at the next request. The
signature is never checked here instead: it does not say who signed out.
"""

import asyncio
import logging
import os
import re
import ssl
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Self

import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

logger = logging.getLogger("uvicorn.error")
# Seconds, for the whole answer. Without one, the request is refused.
TIMEOUT = 2.0
# At the same time: more of them wait, within the same two seconds.
CALLS = 20
# RFC 6750, 2.1.
TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*")
LONGEST_TOKEN = 8192
PRIVATE = {"Cache-Control": "no-store"}
TLS_FILES = ("ACCOUNTS_TLS_CA_FILE", "ACCOUNTS_TLS_CERT_FILE", "ACCOUNTS_TLS_KEY_FILE")


class Certificate:
    """What this service shows, and the authority that it trusts.

    The files are read again when they changed: a new connection uses the renewed ones.
    """

    def __init__(self, ca: str, certificate: str, key: str) -> None:
        self.files = certificate, key
        self.read_at = 0
        self.context = ssl.create_default_context(cafile=ca)
        self.context.minimum_version = ssl.TLSVersion.TLSv1_3
        self.refresh()

    def refresh(self) -> None:
        changed_at = os.stat(self.files[0]).st_mtime_ns
        if changed_at != self.read_at:
            self.context.load_cert_chain(*self.files)
            self.read_at = changed_at


class Unanswered(Exception):
    """Nobody can say whether the token is worth something."""


@dataclass(frozen=True)
class Accounts:
    """Asks the accounts, with the name and the secret of this service (RFC 7662)."""

    url: str
    name: str
    secret_file: Path
    certificate: Certificate | None = None
    # Of the tests, in place of the network.
    transport: httpx.AsyncBaseTransport | None = None

    @classmethod
    def from_environment(cls, environment: Mapping[str, str]) -> Self | None:
        """None without ACCOUNTS_URL: this api then knows nobody."""
        if not (url := environment.get("ACCOUNTS_URL", "")):
            return None
        files = [environment.get(name, "") for name in TLS_FILES]
        if any(files) and not all(files):
            raise ValueError(f"{', '.join(TLS_FILES)} go together")
        if url.startswith("https://") != all(files):
            raise ValueError("an ACCOUNTS_URL in https:// goes with ACCOUNTS_TLS_*")
        if not (secret := environment.get("ACCOUNTS_SECRET_FILE")):
            raise ValueError("ACCOUNTS_URL needs ACCOUNTS_SECRET_FILE")
        return cls(
            url.rstrip("/"),
            environment.get("ACCOUNTS_CLIENT") or "vps-api",
            Path(secret),
            Certificate(*files) if all(files) else None,
        )

    def open(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.url,
            verify=self.certificate.context if self.certificate else True,
            transport=self.transport,
            timeout=TIMEOUT,
            # The accounts close a connection that waits for 5 seconds.
            limits=httpx.Limits(max_connections=CALLS, keepalive_expiry=3),
            # No proxy of the environment: it would read the tokens.
            trust_env=False,
        )

    async def ask(self, client: httpx.AsyncClient, token: str) -> dict[str, Any]:
        try:
            # The secret is read each time: one that was replaced needs no restart.
            secret = self.secret_file.read_text().strip()
            if self.certificate:
                self.certificate.refresh()
            async with asyncio.timeout(TIMEOUT):
                answer = await client.post(
                    "/introspect", data={"token": token}, auth=(self.name, secret)
                )
            answer.raise_for_status()
            found = answer.json()
        except (OSError, httpx.HTTPError, ValueError) as error:
            # TimeoutError and ssl.SSLError are an OSError. The text of the error is not
            # written: only its kind is known to hold nothing of the request.
            raise Unanswered(type(error).__name__) from error
        if not isinstance(found, dict):
            raise Unanswered("not an object")
        return found


@dataclass(frozen=True)
class Person:
    """Who signed in, with the roles that they have in this api now."""

    id: str
    roles: frozenset[str]


def refused(error: str = "") -> HTTPException:
    """RFC 6750, 3: no code of error for who brings no token."""
    challenge = "Bearer" + (f' error="{error}"' if error else "")
    headers = {**PRIVATE, "WWW-Authenticate": challenge}
    return HTTPException(401, "this needs somebody who signed in", headers)


def read_person(answer: dict[str, Any], name: str) -> Person | None:
    """The person, only when the token is worth something and is for this service."""
    audiences, subject = answer.get("aud"), answer.get("sub")
    if answer.get("active") is not True:
        return None
    # A text would also contain a part of a longer name.
    if not isinstance(audiences, list) or name not in audiences:
        return None
    if not isinstance(subject, str) or not subject:
        return None
    roles = answer.get("roles")
    known = roles if isinstance(roles, list) else []
    return Person(subject, frozenset(role for role in known if isinstance(role, str)))


Bearer = Annotated[
    HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
]


async def signed_in(request: Request, bearer: Bearer) -> Person:
    """The person of the token in the Authorization header. A cookie is never read."""
    if bearer is None:
        raise refused()
    token = bearer.credentials
    if len(token) > LONGEST_TOKEN or not TOKEN.fullmatch(token):
        raise refused("invalid_token")
    accounts: Accounts = request.app.state.accounts
    try:
        answer = await accounts.ask(request.app.state.accounts_client, token)
    except Unanswered as error:
        logger.warning("the accounts do not answer: %s", error)
        text = "the accounts do not answer"
        raise HTTPException(503, text, {**PRIVATE, "Retry-After": "5"}) from error
    person = read_person(answer, accounts.name)
    if person is None:
        raise refused("invalid_token")
    return person


SignedIn = Annotated[Person, Depends(signed_in)]


def has_role(role: str) -> Callable[[Person], Person]:
    """For a route that needs a role: `Annotated[Person, Depends(has_role("admin"))]`."""

    def check(person: SignedIn) -> Person:
        if role not in person.roles:
            challenge = 'Bearer error="insufficient_scope"'
            headers = {**PRIVATE, "WWW-Authenticate": challenge}
            raise HTTPException(403, f"this needs the role {role}", headers)
        return person

    return check
