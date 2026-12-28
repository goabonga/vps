# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What every route needs: cookies, forms, protection against other sites, answers."""

import asyncio
import hmac
import ipaddress
import json
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlencode

from fastapi import Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from sqlalchemy.orm import Session
from starlette.requests import ClientDisconnect

from vps_auth.keyring import Keyring
from vps_auth.models import Account, SignIn
from vps_auth.protocol.authorization import AuthorizationRequest, Returned, check
from vps_auth.protocol.clients import authenticate
from vps_auth.protocol.errors import ProtocolError, Untrusted
from vps_auth.protocol.parameters import LONGEST, decode
from vps_auth.protocol.redirects import add_parameters, origin
from vps_auth.service import Service
from vps_auth.sign_ins import RECENT, find

# The prefix makes the browser refuse a cookie that another host of the domain set, or that
# came without TLS.
SESSION, VISIT, ATTEMPT = "__Host-session", "__Host-visit", "__Host-attempt"
SESSION_LASTS = 30 * 24 * 3600
# The browsers where somebody signed in before. Nothing about them is kept here: the cookie
# proves it, and only says it for the addresses that it is asked about.
KNOWN, KNOWN_LASTS, KNOWN_MOST = "__Host-known", 365 * 24 * 3600, 5
FORM = "application/x-www-form-urlencoded"
# Who has it is answered first when many ask: it opens nothing else.
PLACE, PLACE_LASTS = "__Host-place", 90 * 24 * 3600
# In the scope of a request that has such a place: it uses connections that the others do not.
KEPT = "vps_auth.kept"
# The address of who calls, when the proxy in front did not write it.
UNKNOWN = "unknown"

templates = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=True,
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
    # They never change while the service runs: they are not looked at again.
    auto_reload=False,
)


# Seconds, for a form of some kilobytes.
BODY_LASTS = 5.0


async def body(request: Request) -> bytes:
    """The body, without ever reading more than what a form of ours holds, nor waiting."""
    content = b""
    try:
        async with asyncio.timeout(BODY_LASTS):
            async for part in request.stream():
                content += part
                if len(content) > LONGEST * 2:
                    raise HTTPException(413, "too long")
    except TimeoutError as error:
        # The connection too: the rest would still come.
        raise HTTPException(408, "too slow", {"Connection": "close"}) from error
    except ClientDisconnect as error:
        # Nobody reads this answer: it only keeps an error out of the log.
        raise HTTPException(400, "not finished") from error
    return content


Body = Annotated[bytes, Depends(body)]


def proved_by(browser: str, account: Account | None, kind: str) -> str:
    """For an address without an account, something as long: it takes the same time."""
    owner = f"{account.id} {account.password}" if account else "-" * 134
    return f"browser {browser} {owner} {kind}"


def read_address(text: str) -> str:
    """An IPv6 subscriber has a /64: it counts for one."""
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return UNKNOWN
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network((int(address), 64), strict=False))
    return str(address)


@dataclass(frozen=True)
class Person:
    """Who the server of an application calls for."""

    address: str
    browser: str
    cookies: Mapping[str, str]


@dataclass(frozen=True)
class Context:
    """A request, and the service that answers it."""

    request: Request
    service: Service
    keyring: Keyring
    # Somebody on the page of an application of ours, whose server calls for them.
    person: Person | None = None

    @property
    def address(self) -> str:
        """Who calls.

        The proxy adds the address that it saw at the end of the header. What comes before is
        what the caller wrote, and is not read.
        """
        if self.person:
            return self.person.address
        name = self.service.settings.address_header
        text = self.request.client.host if self.request.client else ""
        if name:
            text = ",".join(self.request.headers.getlist(name))
            text = text.rpartition(",")[2].strip()
        return read_address(text)

    @property
    def browser(self) -> str:
        if self.person:
            return self.person.browser
        return describe(self.request.headers.get("user-agent", ""))

    def cookie(self, name: str) -> str | None:
        """Never the cookies of the request when the server of an application made it."""
        cookies = self.person.cookies if self.person else self.request.cookies
        return cookies.get(name)

    def signed_in(self, db: Session) -> tuple[SignIn, Account] | None:
        sign_in = find(db, self.cookie(SESSION), self.service.now())
        return (sign_in, db.get_one(Account, sign_in.account_id)) if sign_in else None

    def known_browser(
        self, account: Account | None, strong: bool = False
    ) -> str | None:
        """The identifier of this browser, if this account signed in with it before.

        Or if it did with a second factor. The proof ends with the password: a browser of
        somebody who had the previous one is a new browser again.
        """
        browser, *proofs = (self.cookie(KNOWN) or "").split(".")
        if not browser:
            return None
        macs = [
            mac
            for kind in (("mfa",) if strong else ("mfa", "pwd"))
            for mac in self.service.settings.vault.all_macs(
                proved_by(browser, account, kind)
            )
        ]
        found = any(
            hmac.compare_digest(mac.encode(), proof.encode("utf-8", "replace"))
            for mac in macs
            for proof in proofs[:KNOWN_MOST]
        )
        return browser if account and found else None

    def remember_browser(
        self, response: Response, account: Account, strong: bool = False
    ) -> None:
        self.give_place(response, account)
        set_cookie(response, KNOWN, self.known_value(account, strong), KNOWN_LASTS)

    def known_value(self, account: Account, strong: bool = False) -> str:
        """What proves later that this account signed in with this browser."""
        browser, *proofs = (self.cookie(KNOWN) or "").split(".")
        if not self.known_browser(account, strong):
            if not proofs:
                browser = secrets.token_urlsafe(16)
            kind = "mfa" if strong else "pwd"
            proof = self.service.settings.vault.mac(proved_by(browser, account, kind))
            proofs = [proof, *proofs][:KNOWN_MOST]
        return ".".join([browser, *proofs])

    @property
    def place(self) -> str | None:
        """The account that signed in here, for the lines only. Read without the database.

        Only a sign-in gives one, or a link of the account. What counts is the account, not
        the cookie: a copy, or many sign-ins, give no more places than one.
        """
        if not (written := self.cookie(PLACE)):
            return None
        name, until, proof = [*written.split("-"), "", ""][:3]
        macs = self.service.settings.vault.all_macs(f"place {name} {until}")
        given = proof.encode("utf-8", "replace")
        right = any(hmac.compare_digest(mac.encode(), given) for mac in macs)
        return f"account {name}" if right and int(until) > self.moment else None

    @property
    def moment(self) -> int:
        return int(self.service.now().timestamp())

    def give_place(self, response: Response, account: Account) -> None:
        set_cookie(response, PLACE, self.place_value(account), PLACE_LASTS)

    def place_value(self, account: Account) -> str:
        mac = self.service.settings.vault.mac
        name, until = mac(f"holder {account.id}")[:32], self.moment + PLACE_LASTS
        return f"{name}-{until}-{mac(f'place {name} {until}')}"

    def calling(self, content: bytes) -> str | None:
        """The application whose server calls, with its secret."""
        header = self.request.headers.get("authorization")
        try:
            values = decode(content.decode("ascii"))
            client = authenticate(self.service.settings.clients, header, values)
        except (ProtocolError, UnicodeDecodeError):
            return None
        return None if client.device else f"client {client.id}"

    def is_recent(self, sign_in: SignIn) -> bool:
        return self.service.now() - sign_in.authenticated_at < RECENT

    def form(self, content: bytes) -> dict[str, str]:
        """The form of one of our pages, and of no other site.

        Two proofs: the origin that the browser writes, and a value that only our page has.
        """
        if self.request.headers.get("content-type", "").split(";")[0].strip() != FORM:
            raise HTTPException(415, "a form is expected")
        try:
            values = decode(content.decode("ascii"))
        except (ProtocolError, UnicodeDecodeError) as error:
            raise HTTPException(400, "the form cannot be read") from error
        self.check_ours(values.pop("csrf", ""))
        return values

    def json(self, content: bytes) -> dict[str, Any]:
        """The same for a script of our pages."""
        self.check_ours(self.request.headers.get("x-csrf", ""))
        try:
            values = json.loads(content)
        except (ValueError, RecursionError) as error:
            raise HTTPException(400, "the request cannot be read") from error
        if not isinstance(values, dict):
            raise HTTPException(400, "an object is expected")
        return values

    def csrf(self, visit: str) -> str:
        """The value of our forms: for this browser, and for who is signed in with it now.

        A page that is still open when somebody else signs in does nothing to them.
        """
        session = self.cookie(SESSION) or ""
        said = b"form " + session.encode("utf-8", "replace")
        return hmac.digest(visit.encode("utf-8", "replace"), said, "sha256").hex()

    def check_ours(self, given: str) -> None:
        visit = self.cookie(VISIT) or ""
        same = self.request.headers.get("origin") == self.service.settings.issuer
        wanted = self.csrf(visit).encode()
        right = hmac.compare_digest(wanted, given.encode("utf-8", "replace"))
        if not (visit and same and right):
            raise HTTPException(403, "This form is not one of ours, or it is too old.")


# In this order: most browsers also name the ones that they look like.
PROGRAMS = {"Edg": "Edge", "OPR": "Opera", "Firefox": "Firefox", "FxiOS": "Firefox"}
PROGRAMS |= {"Chrome": "Chrome", "CriOS": "Chrome", "Safari": "Safari"}
SYSTEMS = {"Android": "Android", "iPhone": "iPhone", "iPad": "iPad"}
SYSTEMS |= {"Windows": "Windows", "Mac OS": "macOS", "Linux": "Linux"}


def describe(agent: str) -> str:
    """What a person recognizes, and nothing more of what the browser says."""
    program = next((v for k, v in PROGRAMS.items() if k in agent), "Unknown browser")
    system = next((v for k, v in SYSTEMS.items() if k in agent), "")
    return f"{program} on {system}" if system else program


def context(request: Request) -> Context:
    state = request.app.state
    service = state.kept if request.scope.get(KEPT) else state.service
    return Context(request, service, state.keyring)


Ctx = Annotated[Context, Depends(context)]


def set_cookie(
    response: Response, name: str, value: str, lasts: int | None = None
) -> None:
    """Lax: the browser sends it when an application sends the user here."""
    response.set_cookie(
        name, value, max_age=lasts, path="/", secure=True, httponly=True, samesite="lax"
    )


def drop_cookie(response: Response, name: str) -> None:
    response.delete_cookie(name, path="/", secure=True, httponly=True, samesite="lax")


def redirect(address: str) -> RedirectResponse:
    """303: the browser never sends a form again to where it is sent (RFC 9700, 4.12)."""
    return RedirectResponse(address, 303, headers={"Cache-Control": "no-store"})


def read_request(ctx: Context, text: str) -> tuple[str, AuthorizationRequest | None]:
    """The authorization request that a page carries, checked again each time.

    It only ever leads to /authorize, which checks it too: a page cannot be made to send
    somebody somewhere else.
    """
    if not text:
        return "", None
    try:
        values = decode(text)
        if set(values) == {"user_code"}:
            # Somebody who must sign in before they accept a device.
            return urlencode(values), None
        return urlencode(values), check(values, ctx.service.settings.clients)
    except (ProtocolError, Untrusted):
        return "", None


def after(text: str) -> str:
    """Where a sign-in leads: to the application that asked, or to the account."""
    if text.startswith("user_code="):
        return f"/device?{text}"
    return f"/authorize?{text}" if text else "/account"


def page(
    ctx: Context, template: str, status: int = 200, request: str = "", **values: Any
) -> HTMLResponse:
    """A page of ours, with a policy that lets it load and call nothing else."""
    settings = ctx.service.settings
    text, asked = read_request(ctx, request)
    visit = ctx.cookie(VISIT)
    fresh = visit or secrets.token_urlsafe(32)
    content = templates.get_template(template).render(
        product=settings.product_name,
        csrf=ctx.csrf(fresh),
        request=text,
        client=asked.client if asked else None,
        sign_up_open=settings.sign_up_open,
        mail=settings.mail is not None,
        **values,
    )
    response = HTMLResponse(content, status, headers={"Cache-Control": "no-store"})
    # The browser follows the policy up to the end of a form's redirections: the address of
    # the application, that was checked, must be in it.
    targets = f" {origin(asked.redirect_uri)}" if asked else ""
    response.headers["Content-Security-Policy"] = policy(targets)
    if not visit:
        set_cookie(response, VISIT, fresh)
    return response


def policy(targets: str = "") -> str:
    return (
        "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self' data:;"
        f" connect-src 'self'; form-action 'self'{targets}; base-uri 'none';"
        " frame-ancestors 'none'"
    )


# For every answer, the ones of the gate too.
HEADERS = {
    "Content-Security-Policy": policy(),
    "Cross-Origin-Opener-Policy": "same-origin",
    # Not "no-referrer": the browser would hide the origin of our own forms.
    "Referrer-Policy": "same-origin",
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}


def answer_error(ctx: Context, error: Returned) -> RedirectResponse:
    """RFC 6749, 4.1.2.1, with the issuer (RFC 9207, 2)."""
    values = {
        "error": error.code,
        "error_description": error.description,
        "iss": ctx.service.settings.issuer,
        **({"state": error.state} if error.state else {}),
    }
    return redirect(add_parameters(error.redirect_uri, values))
