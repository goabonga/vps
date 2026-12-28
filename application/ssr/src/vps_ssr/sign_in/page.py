# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""The password is typed on our page: this server brings it to the accounts.

It is read, sent and forgotten: it is never written, neither in a log, nor in Redis, nor in a
cookie, and no answer repeats it. The browser still only gets the cookie of its session.
"""

import asyncio
import ipaddress
import json
import logging
import secrets
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.responses import JSONResponse

from vps_ssr.sign_in import Invalid, Unavailable
from vps_ssr.sign_in.provider import Refused
from vps_ssr.sign_in.routes import (
    HERE,
    PRIVATE,
    SESSION,
    Desk,
    check_page,
    desk_of,
    drop,
)
from vps_ssr.sign_in.sealing import Sealer
from vps_ssr.sign_in.sessions import LONGEST

logger = logging.getLogger("uvicorn.error")
router = APIRouter(include_in_schema=False)
# A sign-in that waits for its second factor, and what the accounts know this browser by.
STEP, KNOWN = "__Host-vps-step", "__Host-vps-known"
STEP_LASTS, KNOWN_LASTS = 600, 365 * 24 * 3600
LARGEST_BODY, LONGEST_TEXT, BODY_LASTS = 8 * 1024, 1000, 5.0
# At the same time, in all and for one network: the accounts have a few places for this server,
# and the sessions that are renewed need some too.
AT_ONCE, FOR_ONE = 8, 2


class Wrong(Exception):
    """What the page sent cannot be read."""


class Crowded(Exception):
    """Too many ask at the same time."""


@dataclass
class Line:
    counts: Counter[str] = field(default_factory=Counter)

    @asynccontextmanager
    async def place(self, name: str) -> AsyncIterator[None]:
        if self.counts.total() >= AT_ONCE or self.counts[name] >= FOR_ONE:
            raise Crowded
        self.counts[name] += 1
        try:
            yield
        finally:
            self.counts[name] -= 1
            if not self.counts[name]:
                del self.counts[name]


def address_of(request: Request, header: str) -> str:
    """Who types. The proxy in front adds the address that it saw at the end of the header:
    what comes before is what the caller wrote, and is not read."""
    text = request.client.host if request.client else ""
    if header:
        text = ",".join(request.headers.getlist(header)).rpartition(",")[2].strip()
    try:
        return str(ipaddress.ip_address(text))
    except ValueError as error:
        # The accounts count by it: without it, everybody would be the same person.
        raise Unavailable("nobody says who calls") from error


def network_of(address: str) -> str:
    if ":" not in address:
        return address
    return str(ipaddress.ip_network((address, 64), strict=False))


async def read(request: Request, *names: str) -> dict[str, str]:
    """The texts of these names. The error never says what was sent."""
    kind = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    content = b""
    try:
        async with asyncio.timeout(BODY_LASTS):
            async for part in request.stream():
                content += part
                if len(content) > LARGEST_BODY:
                    raise Wrong
        values = json.loads(content)
    except (TimeoutError, ValueError, RecursionError) as error:
        raise Wrong from error
    if kind != "application/json" or not isinstance(values, dict):
        raise Wrong
    found = {name: values.get(name) for name in names}
    if not all(isinstance(text, str) and is_text(text) for text in found.values()):
        raise Wrong
    return {name: str(text) for name, text in found.items()}


def is_text(text: str) -> bool:
    """What a form can carry: neither half a character nor a null one."""
    try:
        text.encode()
    except UnicodeEncodeError:
        return False
    return len(text) <= LONGEST_TEXT and "\0" not in text


def told(result: str, status: int = 200, **more: Any) -> Response:
    return JSONResponse({"result": result, **more}, status, PRIVATE)


@dataclass(frozen=True)
class Visitor:
    """Who types, for the accounts: their limits and their log are about this person."""

    desk: Desk
    request: Request
    address: str

    def sealer(self) -> Sealer:
        return Sealer.read(self.desk.settings.keys_file)

    def opened(self, name: str) -> dict[str, Any]:
        """What we wrote in a cookie. Nothing when it is not there, or not from us."""
        try:
            sealed = bytes.fromhex(self.request.cookies.get(name, ""))
            content: dict[str, Any] = json.loads(self.sealer().open(sealed, name))
        except (Invalid, ValueError):
            return {}
        return content

    def keep(
        self, response: Response, name: str, lasts: int, content: dict[str, Any]
    ) -> None:
        sealed = self.sealer().seal(json.dumps(content).encode(), name)
        self.desk.set_cookie(response, name, sealed.hex(), lasts)

    async def ask(
        self, path: str, values: dict[str, str]
    ) -> tuple[int, dict[str, Any]]:
        person = {
            "client_address": self.address,
            "user_agent": self.request.headers.get("user-agent", "")[:500],
            "known_browser": self.opened(KNOWN).get("known", ""),
        }
        line: Line = self.request.app.state.line
        async with line.place(network_of(self.address)):
            answer = await self.desk.provider.challenge(path, {**values, **person})
        if answer[0] == 429:
            raise Crowded
        return answer

    async def sign_in(
        self, values: dict[str, str], started: dict[str, str]
    ) -> Response:
        """The next step, or the session."""
        asked = self.desk.provider.challenged(started["nonce"], started["verifier"])
        status, content = await self.ask("", {**asked, **values})
        error = content.get("error")
        if status == 200:
            return await self.enter(content, started)
        if error == "insufficient_authorization":
            step = {
                **started,
                "session": str(content.get("auth_session", "")),
                "at": self.desk.clock(),
            }
            factors = [str(name) for name in content.get("factors", [])]
            response = told("code", factors=factors)
            self.keep(response, STEP, STEP_LASTS, step)
            return response
        if error == "redirect_to_web":
            return drop(told("accounts"), STEP)
        if error == "invalid_session":
            return drop(told("over", 400), STEP)
        if error in {"invalid_credentials", "invalid_request"}:
            return told("refused", 400)
        raise Unavailable(f"the accounts: status {status}")

    async def enter(self, content: dict[str, Any], started: dict[str, str]) -> Response:
        previous = self.request.cookies.get(SESSION, "")
        code = str(content.get("authorization_code", ""))
        tokens = await self.desk.provider.exchange(
            code, started["verifier"], redirected=False
        )
        identifier = await self.desk.open(tokens, started["nonce"])
        if previous:
            await self.desk.leave(previous)
        response = drop(told("done"), STEP)
        self.desk.set_cookie(response, SESSION, identifier, LONGEST)
        # Nothing of it is left at the accounts when it ends: see sign_out.
        self.desk.set_cookie(response, HERE, "1", LONGEST)
        self.remember(response, content)
        return response

    def refused(self, status: int, content: dict[str, Any]) -> Response:
        """Why the accounts do not open an account."""
        match content.get("error"):
            case "redirect_to_web":
                return told("accounts")
            case "invalid_email" | "invalid_request":
                return told("refused", 400)
            case "invalid_link":
                return told("over", 400)
            case "weak_password":
                reason = str(content.get("error_description", ""))
                return told("weak", 400, reason=reason)
        raise Unavailable(f"the accounts: status {status}")

    def remember(self, response: Response, content: dict[str, Any]) -> None:
        if known := content.get("known_browser"):
            self.keep(response, KNOWN, KNOWN_LASTS, {"known": str(known)})


def visitor(request: Request) -> Visitor:
    check_page(request)
    desk = desk_of(request)
    return Visitor(desk, request, address_of(request, desk.settings.address_header))


@router.post("/sign-in/password")
async def password(request: Request) -> Response:
    person = visitor(request)
    values = await read(request, "email", "password")
    started = {
        "nonce": secrets.token_urlsafe(32),
        "verifier": secrets.token_urlsafe(48),
    }
    typed = {"username": values["email"], "password": values["password"]}
    return await person.sign_in(typed, started)


@router.post("/sign-in/code")
async def code(request: Request) -> Response:
    """The second factor. The password is not asked again, and was not kept."""
    person = visitor(request)
    values = await read(request, "code")
    step = person.opened(STEP)
    if not step or not 0 <= person.desk.clock() - step["at"] < STEP_LASTS:
        return drop(told("over", 400), STEP)
    started = {name: step[name] for name in ("nonce", "verifier")}
    typed = {"auth_session": step["session"], "otp": values["code"]}
    return await person.sign_in(typed, started)


# The sign-up. The email leads to our page, with a token that only the script of the page reads.


@router.post("/sign-up/email")
async def sign_up(request: Request) -> Response:
    """The answer is the same when the address has an account: only its email tells."""
    person = visitor(request)
    values = await read(request, "email")
    status, content = await person.ask("/sign-up", {"email": values["email"]})
    if status == 200:
        return told("sent")
    return person.refused(status, content)


@router.post("/sign-up/link")
async def link(request: Request) -> Response:
    """For which address it is. Looking does not use it."""
    person = visitor(request)
    values = await read(request, "token")
    status, content = await person.ask("/link", {"token": values["token"]})
    if status == 200:
        return told("link", email=str(content.get("email", "")))
    return person.refused(status, content)


@router.post("/sign-up/password")
async def choose(request: Request) -> Response:
    """Opens the account. It does not sign in, as on the page of the accounts."""
    person = visitor(request)
    status, content = await person.ask(
        "/link", await read(request, "token", "password")
    )
    if status == 200:
        response = told("done")
        person.remember(response, content)
        return response
    return person.refused(status, content)


def add_page(app: FastAPI) -> None:
    app.include_router(router)
    app.state.line = Line()

    @app.exception_handler(Wrong)
    async def wrong(_: Request, __: Wrong) -> Response:
        return told("refused", 400)

    @app.exception_handler(Crowded)
    async def crowded(_: Request, __: Crowded) -> Response:
        response = told("too-many", 429)
        response.headers["Retry-After"] = "5"
        return response

    @app.exception_handler(Refused)
    @app.exception_handler(Invalid)
    async def refused(_: Request, error: Exception) -> Response:
        """The accounts gave a code, then did not accept it."""
        logger.warning("a sign-in on the page failed: %s", type(error).__name__)
        return drop(told("over", 400), STEP)
