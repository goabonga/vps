# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Who enters the console, and what each request must prove.

The console is an application of the provider: the administrator signs in on the page of the
accounts, where their passkeys and their second factor are, and comes back with a code. Its
session belongs to what that sign-in gave: a sign-out, a new password or a disabled account
ends it at once.

`guard` runs before every route, and `check` again in the transaction of every change. A route
is closed unless it is in OPEN: a new one is protected without a word.
"""

import hmac
import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import Annotated, Any
from urllib.parse import quote, unquote, urlencode, urlsplit
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from fastapi.responses import HTMLResponse
from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from vps_auth import accounts, addresses, applications, factors, texts
from vps_auth.grants import Refused, use_code
from vps_auth.models import Account, ConsoleSession, Grant, SignIn
from vps_auth.protocol.clients import digest
from vps_auth.protocol.errors import ProtocolError
from vps_auth.protocol.parameters import decode
from vps_auth.protocol.pkce import challenge_of
from vps_auth.protocol.tokens import ACCESS, MULTIPLE
from vps_auth.service import HOUR, Actor, Limit, Service, lock, logger, new_secret
from vps_auth.settings import CONSOLE
from vps_auth.sign_ins import RECENT, alive
from vps_auth.web.context import (
    FORM,
    Body,
    Context,
    Ctx,
    drop_cookie,
    policy,
    redirect,
    set_cookie,
    templates,
)
from vps_auth.web.pages import write

LOCK = 8_227_749
# Not the names of the pages: on one machine, two ports share their cookies.
SESSION, VISIT = "__Host-console-session", "__Host-console-visit"
LASTS, IDLE = timedelta(hours=8), timedelta(minutes=30)
SEEN_EVERY = timedelta(minutes=1)
VISIT_LASTS = 15 * 60
# Under RECENT: a sign-in that is accepted there is still recent when the browser is back.
MAX_AGE = int(RECENT.total_seconds()) - 60
# Somebody who took a session does not change everything before the emails are read.
CHANGES = Limit("console change", 100, HOUR)
# For each session, and not for the account: one that somebody found does not use up the ones
# of the administrator.
SEARCHES = Limit("console search", 300, HOUR)
# One for each service that an application may call.
MOST = 200
# What answers without a session: the way in.
OPEN = {"/enter", "/back"}
# The pages that only serve to change something: signed in again before they are filled, not
# after.
FORMS: set[str] = set()
# They change nothing, and to leave is always possible: it is not counted.
SEARCHED, LEAVE = {"/people", "/log"}, "/leave"
# A page of the console, and no other address.
LOCAL = re.compile(r"/(?!/)[A-Za-z0-9/_-]*(\?[A-Za-z0-9=&%._+-]*)?")

router = APIRouter()


class SignInFirst(Exception):
    """There is no session, or its sign-in is too old for what is asked."""

    def __init__(self, then: str = "/") -> None:
        super().__init__()
        self.path = f"/enter?{urlencode({'then': then})}"


def local(path: str) -> str:
    return path if LOCAL.fullmatch(path) else "/"


@dataclass(frozen=True)
class Administrator:
    id: UUID
    email: str
    # Whether they signed in a few minutes ago.
    recent: bool


def check(ctx: Context, db: Session, change: bool) -> Administrator:
    """The administrator of this browser. The one place that says who may be here.

    For a change, the account is locked first: what takes its rights away is either finished,
    and nothing is changed here, or it waits for us.
    """
    now = ctx.service.now()
    mine = select(ConsoleSession).where(
        ConsoleSession.digest == digest(ctx.cookie(SESSION) or "")
    )
    session = db.scalar(mine)
    grant = db.get(Grant, session.grant_id) if session else None
    if session is None or grant is None or grant.client_id != CONSOLE:
        raise SignInFirst(back_to(ctx))
    if now >= session.created_at + LASTS or now >= session.seen_at + IDLE:
        raise SignInFirst(back_to(ctx))
    if change:
        owner = select(SignIn.account_id).where(SignIn.id == grant.sign_in_id)
        if (locked := db.scalar(owner)) is not None:
            accounts.lock_account(db, locked)
    sign_in = alive(db, db.get(SignIn, grant.sign_in_id, populate_existing=True), now)
    if sign_in is None:
        raise SignInFirst(back_to(ctx))
    account = db.get_one(Account, sign_in.account_id)
    if not administers(db, account, grant):
        raise HTTPException(403, "This account does not administer the accounts.")
    recent = now - grant.authenticated_at < RECENT
    if change and not recent:
        raise SignInFirst(back_to(ctx))
    if now - session.seen_at >= SEEN_EVERY:
        session.seen_at = now
    return Administrator(account.id, account.email, recent)


def administers(db: Session, account: Account, grant: Grant) -> bool:
    """With a second factor, that the account still has."""
    if not account.administrator or account.disabled_at is not None:
        return False
    return MULTIPLE in grant.methods and factors.proved(db, account, grant.methods)


def back_to(ctx: Context) -> str:
    """The page to show once they signed in. For a form, the one that it was on."""
    url = ctx.request.url
    if ctx.request.method == "GET":
        return local(f"{url.path}?{url.query}" if url.query else url.path)
    came = ctx.request.headers.get("referer", "")
    here = ctx.service.settings.console
    return local(came.removeprefix(here)) if came.startswith(f"{here}/") else "/"


@dataclass(frozen=True)
class Console:
    """A request of an administrator, that was checked, and how to answer it."""

    ctx: Context
    who: Administrator
    later: BackgroundTasks
    form: dict[str, str] = field(default_factory=dict)

    @contextmanager
    def reading(self) -> Iterator[Session]:
        with self.ctx.service.sessions() as db:
            yield db

    @contextmanager
    def changing(self) -> Iterator[tuple[Service, Session]]:
        """The service writes who acts in each line of the audit log.

        One change of the console at a time: two administrators never act on each other.
        """
        actor = Actor("console", self.who.id, self.ctx.address)
        service = replace(self.ctx.service, actor=actor)
        with service.sessions.begin() as db:
            lock(db, LOCK)
            check(self.ctx, db, change=True)
            yield service, db

    @property
    def version(self) -> int:
        """Of what the page showed."""
        given = self.form.get("version", "")
        if not (given.isascii() and given.isdigit() and len(given) < 10):
            raise HTTPException(400, "The form does not say what it changes.")
        return int(given)

    def accepts(self, said: list[str]) -> bool:
        """Whether the page showed exactly this before the answer."""
        given = self.form.get("confirmed", "").encode("utf-8", "replace")
        return not said or hmac.compare_digest(digest(json.dumps(said)).encode(), given)

    def confirm(self, title: str, said: list[str], back: str) -> HTMLResponse:
        """The same form again, with what it breaks."""
        kept = {name: value for name, value in self.form.items() if name != "confirmed"}
        return self.page(
            "confirm.html",
            title=title,
            said=said,
            back=back,
            kept={**kept, "confirmed": digest(json.dumps(said))},
        )

    def tell(self, db: Session, what: str) -> None:
        """An email to every administrator, at each of their addresses, once the change is made:
        else nothing is sent.

        Who took the session of one of them cannot keep it from the others.
        """
        service, who = self.ctx.service, self.who.email
        active = Account.administrator, Account.disabled_at.is_(None)
        moment = accounts.moment_of(service.now())
        for account in db.scalars(select(Account).where(*active).order_by(Account.id)):
            email = texts.administration(
                service.settings, what, who, moment, self.ctx.address
            )
            for address in addresses.emails(db, account):
                write(self.ctx, self.later, accounts.Message(address, email))

    def refresh(self) -> None:
        """This process sees the change at once, the others within a few seconds."""
        try:
            applications.refresh(self.ctx.service)
        except SQLAlchemyError:
            # It is made: the thread that reads them will see it.
            logger.warning(json.dumps({"event": "applications-not-read"}))

    def done(self, path: str) -> Response:
        return redirect(path)

    def page(self, template: str, status: int = 200, /, **values: Any) -> HTMLResponse:
        return render(self.ctx, template, status, who=self.who, **values)


def render(
    ctx: Context, template: str, status: int = 200, /, **values: Any
) -> HTMLResponse:
    settings = ctx.service.settings
    content = templates.get_template(f"console/{template}").render(
        product=f"{settings.product_name} administration",
        csrf=csrf_of(ctx),
        path=ctx.request.url.path,
        issuer=settings.issuer,
        **{"who": None, **values},
    )
    response = HTMLResponse(content, status, headers={"Cache-Control": "no-store"})
    # A form may lead to the page of the accounts, to sign in again.
    response.headers["Content-Security-Policy"] = policy(f" {settings.issuer}")
    return response


def csrf_of(ctx: Context) -> str:
    session = (ctx.cookie(SESSION) or "").encode("utf-8", "replace")
    return hmac.digest(session, b"form of the console", "sha256").hex()


def read_form(ctx: Context, content: bytes) -> dict[str, str]:
    """The form of one of the pages of the console, in the session that it shows."""
    headers = ctx.request.headers
    if headers.get("content-type", "").split(";")[0].strip() != FORM:
        raise HTTPException(415, "a form is expected")
    try:
        values = decode(content.decode("ascii"), MOST)
    except (ProtocolError, UnicodeDecodeError) as error:
        raise HTTPException(
            400, "The form cannot be read, or it is too long."
        ) from error
    given = values.pop("csrf", "").encode("utf-8", "replace")
    same = headers.get("origin") == ctx.service.settings.console
    if not (same and hmac.compare_digest(csrf_of(ctx).encode(), given)):
        raise HTTPException(403, "This form is not one of ours, or it is too old.")
    return values


def guard(ctx: Ctx, content: Body, later: BackgroundTasks) -> Console | None:
    """Before every route of this port."""
    request = ctx.request
    if request.headers.get("host") != urlsplit(ctx.service.settings.console).netloc:
        # Another name leads here: the public gateway, or a page that changed the address of
        # its own name.
        raise HTTPException(421, "The console does not answer to this name.")
    path = getattr(request.scope.get("route"), "path", None)
    if path in OPEN and request.method == "GET":
        return None
    change = request.method != "GET"
    with ctx.service.sessions.begin() as db:
        who = check(ctx, db, change=False)
    form = read_form(ctx, content) if change else {}
    searched = change and path in SEARCHED
    changes = change and not searched and path != LEAVE
    if not who.recent and (path in FORMS or changes):
        raise SignInFirst(back_to(ctx))
    if searched:
        ctx.service.throttle(SEARCHES, digest(ctx.cookie(SESSION) or ""))
    elif changes:
        ctx.service.throttle(CHANGES, str(who.id))
    return Console(ctx, who, later, form)


def entered(console: Annotated[Console | None, Depends(guard)]) -> Console:
    if console is None:
        raise HTTPException(500, "this route is open")
    return console


Con = Annotated[Console, Depends(entered)]


# The way in.


def derived(secret: str, use: str) -> str:
    """The state and the verifier of one visit: only its cookie is kept."""
    return hmac.digest(secret.encode(), use.encode(), "sha256").hex()


@router.get("/enter")
def enter(ctx: Ctx) -> Response:
    """Sends the administrator to the page of the accounts (OpenID Connect Core, 3.1.2.1).

    max_age and acr_values are asked, and checked when they are back: a person can take them
    away from the address of their own browser.
    """
    settings, secret = ctx.service.settings, new_secret()
    then = local(ctx.request.query_params.get("then", "/"))
    values = {
        "client_id": CONSOLE,
        "redirect_uri": f"{settings.console}/back",
        "response_type": "code",
        "scope": "openid",
        "state": derived(secret, "state"),
        "code_challenge": challenge_of(derived(secret, "verifier")),
        "code_challenge_method": "S256",
        "max_age": str(MAX_AGE),
        "acr_values": MULTIPLE,
    }
    response = redirect(f"{settings.issuer}/authorize?{urlencode(values)}")
    set_cookie(response, VISIT, f"{secret}.{quote(then, safe='')}", VISIT_LASTS)
    return response


@router.get("/back")
def back(ctx: Ctx) -> Response:
    """The code becomes a session. No request is made: the provider is this process."""
    service, given = ctx.service, ctx.request.query_params
    secret, _, then = (ctx.cookie(VISIT) or "").partition(".")
    state = given.get("state", "").encode("utf-8", "replace")
    if not secret or not hmac.compare_digest(derived(secret, "state").encode(), state):
        raise HTTPException(400, "This sign-in did not start here. Start again.")
    if given.get("iss") != service.settings.issuer or "code" not in given:
        raise HTTPException(400, "The sign-in was not accepted. Start again.")
    issuer, token = ctx.keyring.get(), new_secret()
    client = service.settings.clients[CONSOLE]
    parameters = {
        "code": given["code"],
        "redirect_uri": f"{service.settings.console}/back",
        "code_verifier": derived(secret, "verifier"),
    }
    with service.sessions.begin() as db:
        try:
            answer = use_code(service, db, client, issuer, parameters)
        except (Refused, ProtocolError):
            # What a second use of the code ended is written.
            found = None
        else:
            # Nobody receives the tokens: the session only keeps what they belong to.
            now = int(service.now().timestamp())
            claims = issuer.read(answer["access_token"], ACCESS, now)
            grant = db.get_one(Grant, UUID(claims["grant"]))
            found = open_session(ctx, db, grant, token)
    if found is None:
        raise HTTPException(400, "The sign-in was not accepted. Start again.")
    if not found:
        raise HTTPException(403, "This account does not administer the accounts.")
    response = redirect(local(unquote(then)))
    drop_cookie(response, VISIT)
    set_cookie(response, SESSION, token)
    return response


def open_session(ctx: Context, db: Session, grant: Grant, token: str) -> bool:
    service, now = ctx.service, ctx.service.now()
    account = db.get_one(Account, db.get_one(SignIn, grant.sign_in_id).account_id)
    allowed = administers(db, account, grant)
    if not allowed or now - grant.authenticated_at >= RECENT:
        db.delete(grant)
        service.record(db, "console-refused", account.id, address=ctx.address)
        return False
    close_session(ctx, db)
    db.add(
        ConsoleSession(
            digest=digest(token), grant_id=grant.id, created_at=now, seen_at=now
        )
    )
    service.record(db, "console-entered", account.id, address=ctx.address)
    return True


def close_session(ctx: Context, db: Session) -> None:
    """The one of this browser, with what the sign-in gave to it."""
    mine = select(ConsoleSession.grant_id).where(
        ConsoleSession.digest == digest(ctx.cookie(SESSION) or "")
    )
    db.execute(
        delete(Grant).where(Grant.id.in_(mine)),
        execution_options={"synchronize_session": False},
    )


@router.get("/")
def home(console: Con) -> Response:
    return console.page("home.html")


@router.post("/leave")
def leave(console: Con) -> Response:
    """Leaves the console, then asks whether to sign out of everything."""
    ctx = console.ctx
    with ctx.service.sessions.begin() as db:
        close_session(ctx, db)
    query = urlencode({"client_id": CONSOLE})
    response = redirect(f"{ctx.service.settings.issuer}/logout?{query}")
    drop_cookie(response, SESSION)
    return response


def sentence(text: str) -> str:
    """The commands say the same without a capital letter."""
    return text[:1].upper() + text[1:].removesuffix(".") + "."


def problem(ctx: Context, status: int, message: str) -> Response:
    return render(ctx, "error.html", status, message=sentence(message))
