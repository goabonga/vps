# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The pages of the accounts."""

import json
import uuid
from collections.abc import Callable, Collection
from functools import partial
from typing import Any
from urllib.parse import urlencode, urlsplit

import segno
from fastapi import APIRouter, BackgroundTasks, HTTPException, Response
from fastapi.responses import JSONResponse
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from vps_auth import (
    accounts,
    addresses,
    devices,
    factors,
    passkeys,
    passwords,
    personal_tokens,
    texts,
    totp,
)
from vps_auth.groups import groups_of, roles_of
from vps_auth.models import (
    Account,
    Address,
    Consent,
    Link,
    Passkey,
    RecoveryCode,
    SignIn,
)
from vps_auth.protocol.authorization import AuthorizationRequest, needs_sign_in
from vps_auth.protocol.clients import Client, allowed, digest
from vps_auth.protocol.tokens import MULTIPLE
from vps_auth.service import (
    ATTACKED_MAIL,
    LINK_ADDRESS,
    MAIL_ADDRESS,
    MAIL_TO,
    MAILBOX,
    PASSKEY_ADDRESS,
    TooMany,
)
from vps_auth.sign_ins import end, end_all, start, take_back
from vps_auth.vault import Unreadable
from vps_auth.watch import DEVICES, EMAILS
from vps_auth.web.context import (
    ATTEMPT,
    SESSION,
    SESSION_LASTS,
    Body,
    Context,
    Ctx,
    after,
    drop_cookie,
    page,
    read_request,
    redirect,
    set_cookie,
)
from vps_auth.web.protocol import (
    accept,
    close,
    consented,
    hinted,
    needs_factor,
    refuse,
    seen,
)

router = APIRouter()
WRONG = (
    "The email address or the password is not right. After many tries, the right ones are "
    "refused too, for a while."
)
WRONG_CODE = "This code is not right, or it was already used."
WRONG_PASSKEY = "This passkey was not accepted. Start again."
WRONG_DEVICE = "This code is not known, or it is over. Look at your device again."
WRONG_EMAIL = "This is not an email address that can be used."
NO_EMAIL = "This service sends no email. Ask its administrator."
OVER = "This link is not valid any more. Ask for another one."
ELSEWHERE = "Sign in to the account that asked for it in this browser, then open the link again."
UNREADABLE = "The request cannot be read."
OLD_FACTOR = (
    "This needs a sign-in with a second factor, and one that was added more than "
    f"{addresses.REGRET.days} days ago."
)
CHANGED = "This page has changed. Read it again, then answer."


def query_of(ctx: Context) -> str:
    return ctx.request.query_params.get("request", "")


def carry(path: str, request: str) -> str:
    return f"{path}?{urlencode({'request': request})}" if request else path


# Sign in.


@router.get("/")
def home() -> Response:
    return redirect("/account")


@router.get("/sign-in")
def sign_in_page(ctx: Ctx) -> Response:
    request = query_of(ctx)
    _, asked = read_request(ctx, request)
    hint = asked.login_hint if asked and asked.login_hint else ""
    return page(ctx, "sign-in.html", request=request, email=hint, error="")


@router.post("/sign-in")
def sign_in(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    form = ctx.form(content)
    request, _ = read_request(ctx, form.get("request", ""))
    typed = form.get("email", "")
    email = accounts.read_email(typed)
    found = None
    if email:
        password = form.get("password", "")
        found = accounts.check_password(
            *(ctx.service, email, password, ctx.address),
            *(ctx.known_browser, ctx.place is not None),
        )
    with ctx.service.sessions.begin() as db:
        account = accounts.still_right(db, found) if found else None
        if account is None:
            typed = typed[:254]
            return page(
                ctx, "sign-in.html", 400, request=request, email=typed, error=WRONG
            )
        if not accounts.has_second_factor(db, account):
            return enter(ctx, db, account, ["pwd"], request, later)
        token = accounts.begin_attempt(ctx.service, db, accounts.SECOND, account.id)
    response = redirect(carry("/second-factor", request))
    set_cookie(response, ATTEMPT, token)
    return response


def enter(
    ctx: Context,
    db: Session,
    account: Account,
    methods: list[str],
    request: str,
    later: BackgroundTasks,
) -> Response:
    """Opens the session, and goes to where the person was going."""
    if not ctx.known_browser(account):
        text = f"A browser that was not used before signed in: {ctx.browser}, {ctx.address}."
        warn(ctx, later, db, account, text)
    token = start(
        ctx.service,
        db,
        account,
        methods,
        ctx.address,
        ctx.browser,
        ctx.cookie(SESSION),
    )
    needed = factors.by_account(ctx.service, account)
    if needed and not accounts.has_second_factor(db, account):
        response = redirect(carry("/factor", request))
    else:
        response = redirect(after(request))
    set_cookie(response, SESSION, token, SESSION_LASTS)
    drop_cookie(response, ATTEMPT)
    ctx.remember_browser(response, account, MULTIPLE in methods)
    return response


def warn(
    ctx: Context, later: BackgroundTasks, db: Session, account: Account, what: str
) -> None:
    """At every address: who added one does not hide from the owner."""
    for address in addresses.used(db, account):
        waits = addresses.must_wait(ctx.service, db, account, address)
        tell(ctx, later, address.email, what, waits)


def write(ctx: Context, later: BackgroundTasks, message: accounts.Message) -> None:
    """Once the answer has left, and only when nothing failed."""
    job = partial(accounts.send, ctx.service, message)
    later.add_task(ctx.service.outbox.put, job)


def answer_by_email(
    ctx: Context, later: BackgroundTasks, make: Callable[[], accounts.Message | None]
) -> None:
    """The lookup too is done after the answer: its time says nothing about the address."""
    service = ctx.service
    later.add_task(
        service.outbox.put, lambda: accounts.send(service, make()), asked=True
    )


def tell(
    ctx: Context, later: BackgroundTasks, email: str, what: str, waits: bool = False
) -> None:
    message = accounts.notice(ctx.service, email, what, waits)
    write(ctx, later, message)


@router.get("/second-factor")
def second_factor_page(ctx: Ctx) -> Response:
    return second_factor(ctx, query_of(ctx))


def second_factor(ctx: Context, request: str, error: str = "") -> Response:
    with ctx.service.sessions() as db:
        attempt = accounts.find_attempt(
            ctx.service, db, ctx.cookie(ATTEMPT), accounts.SECOND
        )
        if attempt is None or attempt.account_id is None:
            return redirect(carry("/sign-in", request))
        account = db.get_one(Account, attempt.account_id)
        return page(
            ctx,
            "second-factor.html",
            400 if error else 200,
            request=request,
            error=error,
            authenticator=account.totp is not None,
            passkey=bool(passkeys.descriptors(db, account.id)),
        )


@router.post("/second-factor")
def check_second_factor(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    form = ctx.form(content)
    request, _ = read_request(ctx, form.get("request", ""))
    service, cookie = ctx.service, ctx.cookie(ATTEMPT)
    with service.sessions() as db:
        attempt = accounts.find_attempt(service, db, cookie, accounts.SECOND)
        account_id = attempt.account_id if attempt else None
        owner = db.get(Account, account_id) if account_id else None
        known = ctx.known_browser(owner, strong=True)
    if account_id is None:
        return redirect(carry("/sign-in", request))
    typed = form.get("code", "")
    used = accounts.check_second_factor(service, account_id, typed, ctx.address, known)
    if used is None:
        return second_factor(ctx, request, WRONG_CODE)
    with service.sessions.begin() as db:
        # Taken after the code, so that an error does not ask the password again.
        if not accounts.take_attempt(service, db, cookie, accounts.SECOND):
            return redirect(carry("/sign-in", request))
        account = db.get_one(Account, account_id)
        if used == "recovery-code":
            left = f"One of its recovery codes was used. {count_codes(db, account)} are left."
            warn(ctx, later, db, account, left)
        return enter(ctx, db, account, ["pwd", "otp", "mfa"], request, later)


@router.post("/passkey/options")
def passkey_options(ctx: Ctx, content: Body) -> JSONResponse:
    """The challenge that the browser gives to the passkey."""
    purpose = ctx.json(content).get("purpose")
    service, cookie = ctx.service, ctx.cookie(ATTEMPT)
    service.throttle_address(PASSKEY_ADDRESS, ctx.address)
    with service.sessions.begin() as db:
        if purpose == accounts.SECOND:
            attempt = accounts.find_attempt(service, db, cookie, accounts.SECOND)
            if attempt is None:
                raise HTTPException(400, "Sign in again.")
            attempt.challenge, options = passkeys.request_options(
                service, db, attempt.account_id
            )
            return JSONResponse(options)
        if purpose == accounts.ADD_PASSKEY:
            _, account = recent(ctx, db)
            challenge, options = passkeys.creation_options(service, db, account)
            token = accounts.begin_attempt(
                service, db, accounts.ADD_PASSKEY, account.id, challenge
            )
        elif purpose == accounts.PASSKEY:
            challenge, options = passkeys.request_options(service, db, None)
            token = accounts.begin_attempt(
                service, db, accounts.PASSKEY, None, challenge
            )
        else:
            raise HTTPException(400, UNREADABLE)
    response = JSONResponse(options)
    set_cookie(response, ATTEMPT, token)
    return response


def read_credential(form: dict[str, str]) -> dict[str, Any]:
    try:
        credential = json.loads(form.get("credential", ""))
    except (ValueError, RecursionError):
        return {}
    return credential if isinstance(credential, dict) else {}


@router.post("/passkey")
def passkey_sign_in(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    form = ctx.form(content)
    request, _ = read_request(ctx, form.get("request", ""))
    service, cookie = ctx.service, ctx.cookie(ATTEMPT)
    service.throttle_address(PASSKEY_ADDRESS, ctx.address)
    with service.sessions.begin() as db:
        attempt = accounts.take_attempt(
            service, db, cookie, accounts.PASSKEY
        ) or accounts.take_attempt(service, db, cookie, accounts.SECOND)
        if attempt:
            account = passkeys.use(service, db, attempt, read_credential(form))
            if account:
                return enter(ctx, db, account, ["mfa", "pop", "user"], request, later)
        service.record(db, "passkey-refused", address=ctx.address)
    return page(
        ctx, "sign-in.html", 400, request=request, email="", error=WRONG_PASSKEY
    )


# Links sent by email.


@router.get("/sign-up")
def sign_up_page(ctx: Ctx) -> Response:
    return page(ctx, "sign-up.html", request=query_of(ctx), sent=False, error="")


@router.post("/sign-up")
def sign_up(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    form = ctx.form(content)
    service = ctx.service
    if not service.settings.sign_up_open:
        raise HTTPException(403, "Accounts are opened by invitation.")
    email = accounts.read_email(form.get("email", ""))
    if email is None:
        return page(ctx, "sign-up.html", 400, sent=False, error=WRONG_EMAIL)
    tighten_mail(ctx)
    count_mail(ctx, accounts.SIGN_UP, email)
    service.saw(EMAILS)
    answer_by_email(ctx, later, lambda: accounts.sign_up_message(service, email))
    return page(ctx, "sign-up.html", sent=True, error="")


@router.get("/recover")
def recover_page(ctx: Ctx) -> Response:
    return page(ctx, "recover.html", sent=False, error="")


@router.post("/recover")
def recover(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    form = ctx.form(content)
    service = ctx.service
    if service.settings.mail is None:
        raise HTTPException(403, NO_EMAIL)
    email = accounts.read_email(form.get("email", ""))
    if email is None:
        return page(ctx, "recover.html", 400, sent=False, error=WRONG_EMAIL)
    ctx.service.throttle_address(MAIL_ADDRESS, ctx.address)
    # A browser where its owner signed in before has a count of its own. For the others, the
    # emails that a stranger asked for are in the mailbox, and their links still work.
    with service.sessions() as db:
        owner = addresses.account_of(db, email)
        known = ctx.known_browser(owner)
    if not known:
        tighten_mail(ctx)
    try:
        service.throttle(MAIL_TO, accounts.RECOVERY, email, *([known] if known else []))
    except TooMany:
        return page(ctx, "recover.html", 429, sent=True, most=MAIL_TO.most, error="")
    service.saw(EMAILS)
    answer_by_email(ctx, later, lambda: accounts.recovery_message(service, email))
    return page(ctx, "recover.html", sent=True, most=0, error="")


def tighten_mail(ctx: Context) -> None:
    if ctx.service.watch.attacked(EMAILS):
        ctx.service.throttle_address(ATTACKED_MAIL, ctx.address)


def count_mail(ctx: Context, purpose: str, email: str) -> None:
    """Nobody can fill somebody's mailbox, nor try many addresses."""
    ctx.service.throttle_address(MAIL_ADDRESS, ctx.address)
    ctx.service.throttle(MAIL_TO, purpose, email)


@router.get("/link")
def link_page(ctx: Ctx) -> Response:
    """It only shows: programs that read the emails open the links too."""
    ctx.service.throttle_address(LINK_ADDRESS, ctx.address)
    token = ctx.request.query_params.get("token", "")
    with ctx.service.sessions() as db:
        return show_link(ctx, accounts.find_link(ctx.service, db, token), token)


def show_link(ctx: Context, link: Link | None, token: str, error: str = "") -> Response:
    if link is None:
        return page(ctx, "error.html", 400, message=OVER)
    return page(
        ctx,
        "link.html",
        400 if error else 200,
        token=token,
        email=link.email,
        purpose=link.purpose,
        error=error,
        shortest=passwords.SHORTEST,
    )


@router.post("/link")
def use_link(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    form = ctx.form(content)
    service, token = ctx.service, form.get("token", "")
    service.throttle_address(LINK_ADDRESS, ctx.address)
    password = form.get("password", "")
    with service.sessions() as db:
        link = accounts.find_link(service, db, token)
        if link is None:
            return show_link(ctx, None, token)
        purpose, email = link.purpose, link.email
        if purpose == accounts.NEW_EMAIL and not is_mine(ctx, db, link):
            return page(ctx, "error.html", 403, message=ELSEWHERE)
        if purpose != accounts.NEW_EMAIL and (
            error := passwords.refusal(password, link.email)
        ):
            return show_link(ctx, link, token, error)
    known = ""
    if purpose != accounts.NEW_EMAIL:
        known = service.passwords.hash(password)
    try:
        with service.sessions.begin() as db:
            taken = accounts.take_link(service, db, token)
            done = apply_link(ctx, db, taken, known, later) if taken else ""
    except IntegrityError:
        # Somebody opened an account with this address in the meantime.
        done = ""
    if not done:
        return page(ctx, "error.html", 400, message=OVER)
    response = page(ctx, "done.html", purpose=purpose, done=done)
    with service.sessions() as db:
        owner = addresses.account_of(db, email)
    # Who reads the emails of an address is its owner: guesses from elsewhere do not count.
    if owner:
        ctx.remember_browser(response, owner)
        if purpose == accounts.RECOVERY:
            accounts.allow_codes_again(service, owner.id)
            # Its links are gone: the next ones are counted from zero.
            service.forget(MAIL_TO, purpose, email)
    return response


def is_mine(ctx: Context, db: Session, link: Link) -> bool:
    """The browser is signed in to the account of the link.

    Somebody who receives a link that they did not ask for would else give their address to
    the account of another.
    """
    found = ctx.signed_in(db)
    return found is not None and found[1].id == link.account_id


def apply_link(
    ctx: Context, db: Session, link: Link, known: str, later: BackgroundTasks
) -> str:
    """What the link was sent for. Gives nothing when it was not done."""
    service = ctx.service
    if link.purpose in {accounts.SIGN_UP, accounts.INVITATION, accounts.FIRST}:
        first = link.purpose == accounts.FIRST
        account = accounts.open_account(service, db, link.email, known, first)
        service.record(db, "account-opened", account.id, address=ctx.address)
        return "opened"
    found = accounts.lock_account(db, link.account_id) if link.account_id else None
    if found is None or found.disabled_at is not None:
        return ""
    if link.purpose == accounts.RECOVERY:
        gone = accounts.recover(service, db, found, link.email, known)
        if gone is None:
            return ""
        text = "Its password was changed, and every session was ended."
        warn(ctx, later, db, found, text)
        for email in gone:
            told = texts.removed_address(
                service.settings, accounts.moment_of(service.now())
            )
            write(ctx, later, accounts.Message(email, told))
        return "recovered"
    if not accounts.add_address(service, db, found, link):
        return ""
    service.record(db, "email-added", found.id, address=ctx.address)
    days = addresses.REGRET.days
    text = (
        "An email address was added to it. It signs in at once, and in "
        f"{days} days it can also choose a new password."
    )
    warn(ctx, later, db, found, text)
    return "added"


# Consent.


@router.get("/consent")
def consent_page(ctx: Ctx) -> Response:
    request, asked = read_request(ctx, query_of(ctx))
    if asked is None:
        return page(ctx, "error.html", 400, message=UNREADABLE)
    with ctx.service.sessions.begin() as db:
        found = ctx.signed_in(db)
        if found is None:
            return redirect(carry("/sign-in", request))
        return show_consent(ctx, db, found[1], request, asked)


def host_of(address: str) -> str:
    """Without what may stand before it: "known.example@" is not where somebody goes."""
    parts = urlsplit(address)
    return f"{parts.hostname}:{parts.port}" if parts.port else str(parts.hostname)


def show_consent(
    ctx: Context,
    db: Session,
    account: Account,
    request: str,
    asked: AuthorizationRequest,
    error: str = "",
) -> Response:
    return page(
        ctx,
        "consent.html",
        409 if error else 200,
        request=request,
        email=account.email,
        host=host_of(asked.redirect_uri),
        scopes=asked.scopes,
        services=called(ctx, db, account, asked.client, asked.scopes),
        shown=shown(ctx, asked.client, asked.scopes),
        error=error,
    )


@router.post("/consent")
def consent(ctx: Ctx, content: Body) -> Response:
    form = ctx.form(content)
    request, asked = read_request(ctx, form.get("request", ""))
    if asked is None:
        return page(ctx, "error.html", 400, message=UNREADABLE)
    if form.get("answer") != "accept":
        return refuse(ctx, asked, "access_denied", "the user did not accept")
    with ctx.service.sessions.begin() as db:
        found = ctx.signed_in(db)
        if found is None:
            return redirect(carry("/sign-in", request))
        now = int(ctx.service.now().timestamp())
        if needs_sign_in(asked, seen(found), now, hinted(ctx, asked)):
            # The application wants a new sign-in, that this page does not replace.
            return redirect(after(request))
        if form.get("shown") != shown(ctx, asked.client, asked.scopes):
            return show_consent(ctx, db, found[1], request, asked, CHANGED)
        keep_consent(ctx, db, found[1], asked)
        if needs_factor(ctx, db, found[1], asked, found[0].methods):
            # It was lost since the page was shown, or the page was never asked for.
            return redirect(after(request))
        return accept(ctx, db, asked, found[0])


def shown(ctx: Context, client: Client, scopes: Collection[str]) -> str:
    """What a page tells that a client gets, for its form: an answer is only for that.

    Compared, not trusted: the settings may change while somebody reads the page.
    """
    told = [words_of(ctx, name, scopes) for name in sorted(client.audiences)]
    names = [client.id, client.name, sorted(scopes), sorted(client.audiences)]
    return digest(json.dumps([names, told]))


def words_of(ctx: Context, name: str, scopes: Collection[str]) -> list[str]:
    """What these scopes let an application do in a service, as the service says it."""
    service = ctx.service.settings.clients.get(name)
    given = sorted(scope for scope in scopes if scope.startswith(f"{name}:"))
    found = (
        [service.words(scope.partition(":")[2]) for scope in given] if service else []
    )
    return [words for words in found if words]


def called(
    ctx: Context,
    db: Session,
    account: Account,
    client: Client,
    scopes: Collection[str],
) -> list[tuple[str, list[str] | None, list[str]]]:
    """The services that accept the tokens of an application, the roles of the person in each
    one, and what the scopes let the application do there.

    No list of roles when the application did not ask for them: its tokens then have none.
    """
    known = [
        (name, ctx.service.settings.clients.get(name)) for name in client.audiences
    ]
    return [
        (
            service.name if service else name,
            roles_of(ctx.service, db, account.id, name) if "roles" in scopes else None,
            words_of(ctx, name, scopes),
        )
        for name, service in known
    ]


def keep_consent(
    ctx: Context, db: Session, account: Account, asked: AuthorizationRequest
) -> None:
    given = db.get(Consent, (account.id, asked.client.id))
    # The page only told what was asked now: what was accepted before is added to it when it was
    # for the same services.
    scopes = sorted({*asked.scopes, *consented(given, asked.client)})
    values = {
        "scopes": scopes,
        "audiences": list(asked.client.audiences),
        "given_at": ctx.service.now(),
    }
    db.execute(
        insert(Consent)
        .values(account_id=account.id, client_id=asked.client.id, **values)
        .on_conflict_do_update(
            index_elements=[Consent.account_id, Consent.client_id], set_=values
        )
    )
    ctx.service.record(db, "consent-given", account.id, asked.client.id)


# The programs without a browser (RFC 8628).


@router.get("/device")
def device_page(ctx: Ctx) -> Response:
    """The code of the address is only written in the form: opening a link accepts nothing."""
    typed = ctx.request.query_params.get("user_code", "")[:20]
    request = urlencode({"user_code": typed or "-"})
    with ctx.service.sessions.begin() as db:
        recent(ctx, db, request)
    return page(ctx, "device.html", code=typed.strip("-"), error="")


@router.post("/device")
def read_device(ctx: Ctx, content: Body) -> Response:
    """Shows who asks. Nothing is decided yet."""
    form = ctx.form(content)
    return decide(ctx, form.get("user_code", ""), None, None, "")


@router.post("/device/answer")
def answer_device(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    form = ctx.form(content)
    answer = form.get("answer")
    if answer not in {"accept", "refuse"}:
        raise HTTPException(400, UNREADABLE)
    seen_there = form.get("shown", "")
    return decide(ctx, form.get("user_code", ""), answer, later, seen_there)


def decide(
    ctx: Context,
    typed: str,
    answer: str | None,
    later: BackgroundTasks | None,
    seen_there: str,
) -> Response:
    """The page that asks, then the answer. A code is a guess each time: it is counted."""
    service, code = ctx.service, devices.read_code(typed)
    request = urlencode({"user_code": typed[:20] or "-"})
    with service.sessions.begin() as db:
        identifier = recent(ctx, db, request)[1].id
    service.throttle_address(devices.TYPE_ADDRESS, ctx.address)
    service.throttle(devices.TYPE_ACCOUNT, str(identifier))
    with service.sessions.begin() as db:
        sign_in, account = recent(ctx, db, request)
        asked = devices.find(service, db, code) if code else None
        if asked is None or code is None:
            service.saw(DEVICES)
            return page(ctx, "device.html", 400, code=typed[:20], error=WRONG_DEVICE)
        if answer == "refuse":
            devices.refuse(service, db, asked, account)
            return page(ctx, "done.html", purpose="refused")
        methods = sign_in.methods
        if not factors.enough(service, db, account, asked.client, methods):
            has_one = accounts.has_second_factor(db, account)
            return redirect(carry("/sign-in" if has_one else "/factor", request))
        waiting, clients = asked.request, service.settings.clients
        scopes = allowed(asked.client, clients, asked.request.scopes)
        now_there = shown(ctx, asked.client, scopes)
        if answer is None or seen_there != now_there:
            return page(
                ctx,
                "device-confirm.html",
                409 if answer else 200,
                error=CHANGED if answer else "",
                shown=now_there,
                name=asked.client.name,
                code=devices.shown(code),
                address=waiting.address,
                same=waiting.address == ctx.address,
                since=waiting.created_at,
                scopes=scopes,
                services=called(ctx, db, account, asked.client, scopes),
                email=account.email,
            )
        # What the page showed, and nothing more.
        devices.accept(service, db, asked, account, sign_in, scopes)
        text = f"{asked.client.name} was accepted on a device, from {waiting.address}."
        if later:
            warn(ctx, later, db, account, text)
    return page(ctx, "done.html", purpose="device")


# The account of who is signed in.


class SignInFirst(Exception):
    """The person must sign in, or sign in again, before this."""

    def __init__(self, request: str = "") -> None:
        super().__init__()
        self.path = carry("/sign-in", request)


def mine(ctx: Context, db: Session) -> tuple[SignIn, Account]:
    found = ctx.signed_in(db)
    if found is None:
        raise SignInFirst
    return found


def check_factor(db: Session, found: tuple[SignIn, Account], request: str = "") -> None:
    """A password alone does not change an account that has a second factor."""
    if accounts.has_second_factor(db, found[1]) and MULTIPLE not in found[0].methods:
        raise SignInFirst(request)


def recent(ctx: Context, db: Session, request: str = "") -> tuple[SignIn, Account]:
    """For what is sensitive: a browser that was left open is not enough.

    Nor a password alone, when the account has a second factor.

    The account is locked first, then the session is read: a change that ends the sessions is
    either finished, and this one is over, or it waits for us.
    """
    owner = select(SignIn.account_id).where(
        SignIn.digest == digest(ctx.cookie(SESSION) or "")
    )
    if (account := db.scalar(owner)) is not None:
        accounts.lock_account(db, account)
    found = ctx.signed_in(db)
    if found is None or not ctx.is_recent(found[0]):
        raise SignInFirst(request)
    check_factor(db, found, request)
    return found


@router.get("/account")
def account_page(ctx: Ctx) -> Response:
    return show_account(ctx)


def show_account(ctx: Context, error: str = "", message: str = "") -> Response:
    clients = ctx.service.settings.clients
    with ctx.service.sessions.begin() as db:
        sign_in, account = mine(ctx, db)
        sessions = select(SignIn).where(SignIn.account_id == account.id)
        keys = select(Passkey).where(Passkey.account_id == account.id)
        given = select(Consent).where(Consent.account_id == account.id)
        return page(
            ctx,
            "account.html",
            400 if error else 200,
            error=error,
            message=message,
            account=account,
            groups=groups_of(db, account.id),
            current=sign_in.id,
            recent=ctx.is_recent(sign_in),
            emails=addresses.emails(db, account),
            former=addresses.former(ctx.service, db, account),
            sessions=list(db.scalars(sessions.order_by(SignIn.seen_at.desc()))),
            passkeys=list(db.scalars(keys.order_by(Passkey.created_at))),
            codes=count_codes(db, account),
            consents=[
                (item, known.name)
                for item in db.scalars(given)
                if (known := clients.get(item.client_id))
            ],
            shortest=passwords.SHORTEST,
            tokens=personal_tokens.list_of(db, account.id, ctx.service.now()),
            tokens_wanted=bool(personal_tokens.accepting(ctx.service)),
        )


def count_codes(db: Session, account: Account) -> int:
    query = select(func.count()).where(RecoveryCode.account_id == account.id)
    return db.scalar(query) or 0


@router.post("/account/sign-out")
def sign_out(ctx: Ctx, content: Body) -> Response:
    ctx.form(content)
    with ctx.service.sessions.begin() as db:
        return close(ctx, db, ctx.signed_in(db))


@router.post("/account/sessions")
def end_sessions(ctx: Ctx, content: Body) -> Response:
    """One session, or every other one."""
    form = ctx.form(content)
    with ctx.service.sessions.begin() as db:
        sign_in, account = mine(ctx, db)
        if form.get("session") == "others":
            end_all(ctx.service, db, account.id, but=sign_in.id)
        else:
            chosen = db.get(SignIn, read_id(form.get("session")))
            if chosen and chosen.account_id == account.id:
                end(ctx.service, db, chosen)
        ctx.service.record(db, "sessions-ended", account.id, address=ctx.address)
    return redirect("/account")


def read_id(text: str | None) -> uuid.UUID:
    try:
        return uuid.UUID(text or "")
    except ValueError as error:
        raise HTTPException(400, UNREADABLE) from error


@router.post("/account/password")
def change_password(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    form = ctx.form(content)
    service = ctx.service
    with service.sessions.begin() as db:
        found = mine(ctx, db)
        check_factor(db, found)
        email, *others = addresses.emails(db, found[1])
    chosen = form.get("password", "")
    for known in (email, *others):
        if error := passwords.refusal(chosen, known):
            return show_account(ctx, error=error)
    current = form.get("current", "")
    checked = accounts.check_password(
        *(service, email, current, ctx.address),
        *(ctx.known_browser, ctx.place is not None),
    )
    if checked is None:
        return show_account(ctx, error="The current password is not right.")
    known = service.passwords.hash(chosen)
    with service.sessions.begin() as db:
        if accounts.still_right(db, checked) is None:
            raise SignInFirst
        sign_in, account = mine(ctx, db)
        check_factor(db, (sign_in, account))
        accounts.set_password(service, db, account, known)
        end_all(service, db, account.id, but=sign_in.id)
        text = "Its password was changed, and the other sessions were ended."
        warn(ctx, later, db, account, text)
        strong = MULTIPLE in sign_in.methods
    response = show_account(ctx, message="Your password was changed.")
    with service.sessions() as db:
        if owner := db.get(Account, checked.account):
            ctx.remember_browser(response, owner, strong)
    return response


@router.get("/account/addresses")
def addresses_page(ctx: Ctx) -> Response:
    return show_addresses(ctx)


def show_addresses(ctx: Context, error: str = "", message: str = "") -> Response:
    service = ctx.service
    with service.sessions.begin() as db:
        sign_in, account = mine(ctx, db)
        used = addresses.used(db, account)
        asked = accounts.waiting(service, db, account)
        return page(
            ctx,
            "addresses.html",
            400 if error else 200,
            error=error,
            message=message,
            default=account.email,
            used=sorted(used, key=lambda item: item.email != account.email),
            new={
                item.email
                for item in used
                if addresses.must_wait(service, db, account, item)
            },
            asked=asked,
            room=len(used) + len(asked) < addresses.MOST,
            most=addresses.MOST,
            former=addresses.former(service, db, account),
            regret=addresses.REGRET,
            recent=ctx.is_recent(sign_in),
            can_forget=may_forget(ctx, db, sign_in, account),
        )


@router.post("/account/addresses")
def add_address(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    """Also sends the link again."""
    form = ctx.form(content)
    service = ctx.service
    email = accounts.read_email(form.get("email", ""))
    with service.sessions.begin() as db:
        _, account = recent(ctx, db)
        identifier = account.id
        error = accounts.refusal(service, db, account, email) if email else WRONG_EMAIL
    if service.settings.mail is None:
        raise HTTPException(403, NO_EMAIL)
    if error or not email:
        return show_addresses(ctx, error=error or WRONG_EMAIL)
    tighten_mail(ctx)
    service.throttle_address(MAIL_ADDRESS, ctx.address)
    # Another account that asks for this address does not use up the emails of this one.
    service.throttle(MAIL_TO, accounts.NEW_EMAIL, email, str(identifier))
    service.throttle(MAILBOX, email)
    service.saw(EMAILS)
    with service.sessions.begin() as db:
        _, account = recent(ctx, db)
        if error := accounts.refusal(service, db, account, email):
            raise HTTPException(400, error)
        # The same line for an address that another account has: its link is not sent.
        link = accounts.new_link(service, db, accounts.NEW_EMAIL, email, account.id)
    answer_by_email(
        ctx, later, lambda: accounts.new_email_message(service, email, link)
    )
    return show_addresses(
        ctx, message=f"Open the link that was sent to {email}, in this browser."
    )


def chosen_address(
    ctx: Context, db: Session, account: Account, form: dict[str, str]
) -> Address:
    """One that the account uses. A page that is too old changes nothing."""
    address = addresses.find(db, account, form.get("email", ""))
    if address is None or address.left_at is not None:
        raise HTTPException(409, CHANGED)
    return address


@router.post("/account/addresses/default")
def choose_address(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    form = ctx.form(content)
    with ctx.service.sessions.begin() as db:
        _, account = recent(ctx, db)
        address = chosen_address(ctx, db, account, form)
        if address.email != account.email:
            account.email = address.email
            db.flush()
            ctx.service.record(db, "email-changed", account.id, address=ctx.address)
            text = "Another of its email addresses is the default one now."
            warn(ctx, later, db, account, text)
    return redirect("/account/addresses")


@router.post("/account/addresses/remove")
def remove_address(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    form = ctx.form(content)
    service = ctx.service
    with service.sessions.begin() as db:
        sign_in, account = recent(ctx, db)
        for link in accounts.waiting(service, db, account):
            if link.email == form.get("email"):
                db.delete(link)
                return redirect("/account/addresses")
        address = chosen_address(ctx, db, account, form)
        if address.email == account.email:
            raise HTTPException(400, "Make another address the default one first.")
        at_once = form.get("at_once") == "yes"
        if at_once and not may_forget(ctx, db, sign_in, account):
            return page(ctx, "error.html", 403, message=OLD_FACTOR)
        email, days = address.email, addresses.REGRET.days
        text = "It cannot sign in any more"
        if addresses.leave(service, db, account, address, at_once, ctx.address):
            still = f"For {days} days, it can still take the account back."
            text = f"{text}. {still}"
            tell(ctx, later, email, f"This email address was removed from it. {text}")
        else:
            text = f"{text}, nor take the account back."
            told = accounts.closed_message(service, email, removed=True)
            write(ctx, later, told)
        warn(ctx, later, db, account, f"An email address was removed from it. {text}")
    return redirect("/account/addresses")


def end_former(
    ctx: Context, db: Session, account: Account, later: BackgroundTasks
) -> bool:
    """Ends at once what the former addresses can do, and tells them, if this session may."""
    session = ctx.signed_in(db)
    if session is None or session[1].id != account.id:
        return False
    if not may_forget(ctx, db, session[0], account):
        return False
    service = ctx.service
    for email in addresses.forget(service, db, account, ctx.address):
        told = accounts.closed_message(service, email)
        write(ctx, later, told)
    return True


def may_forget(ctx: Context, db: Session, sign_in: SignIn, account: Account) -> bool:
    """Whether this session can end the right of the former addresses."""
    old = accounts.has_old_factor(ctx.service, db, account)
    return old and MULTIPLE in sign_in.methods


@router.post("/account/former-addresses/remove")
def forget_addresses(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    """For who lost the mailbox. Not for who only has the password, nor a new factor: they
    would close the way back of the owner."""
    ctx.form(content)
    with ctx.service.sessions.begin() as db:
        account = recent(ctx, db)[1]
        if not end_former(ctx, db, account, later):
            return page(ctx, "error.html", 403, message=OLD_FACTOR)
        warn(
            ctx,
            later,
            db,
            account,
            "Its former addresses cannot recover it any more.",
        )
    return redirect("/account/addresses")


@router.get("/factor")
def factor_page(ctx: Ctx) -> Response:
    """Where somebody goes who needs a second factor and has none."""
    request, asked = read_request(ctx, query_of(ctx))
    with ctx.service.sessions.begin() as db:
        _, account = recent(ctx, db, request)
        if accounts.has_second_factor(db, account):
            return redirect(after(request))
        return page(ctx, "factor.html", request=request)


@router.get("/account/authenticator")
def authenticator_page(ctx: Ctx) -> Response:
    """A new secret, that is only kept once a code proves that the phone has it."""
    service = ctx.service
    request, _ = read_request(ctx, query_of(ctx))
    with service.sessions.begin() as db:
        _, account = recent(ctx, db, request)
        secret = totp.new_secret()
        sealed = service.settings.vault.seal(secret, f"totp {account.id}")
        token = accounts.begin_attempt(
            service, db, accounts.ADD_TOTP, account.id, sealed
        )
        response = show_authenticator(ctx, account, secret, request)
    set_cookie(response, ATTEMPT, token)
    return response


def show_authenticator(
    ctx: Context, account: Account, secret: bytes, request: str, error: str = ""
) -> Response:
    address = totp.address(secret, ctx.service.settings.product_name, account.email)
    code = segno.make(address, error="m")
    return page(
        ctx,
        "authenticator.html",
        400 if error else 200,
        request=request,
        image=code.svg_data_uri(scale=5, border=4, light="#ffffff"),
        secret=totp.readable(secret),
        error=error,
    )


@router.post("/account/authenticator")
def add_authenticator(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    form = ctx.form(content)
    request, _ = read_request(ctx, form.get("request", ""))
    service, cookie = ctx.service, ctx.cookie(ATTEMPT)
    with service.sessions.begin() as db:
        sign_in, account = recent(ctx, db, request)
        attempt = accounts.find_attempt(service, db, cookie, accounts.ADD_TOTP)
        sealed = attempt.challenge if attempt else None
        if attempt is None or sealed is None or attempt.account_id != account.id:
            return redirect(carry("/account/authenticator", request))
        try:
            secret = service.unseal(sealed, "totp", account.id)
        except Unreadable:
            # Nothing was added yet: another one is made.
            return redirect(carry("/account/authenticator", request))
        step = totp.matching_step(secret, form.get("code", ""), service.clock())
        if step is None:
            return show_authenticator(ctx, account, secret, request, WRONG_CODE)
        account.totp, account.totp_step = sealed, step
        account.totp_added_at = service.now()
        db.delete(attempt)
        service.record(db, "authenticator-added", account.id, address=ctx.address)
        # The code proves the factor for this session too.
        sign_in.methods = sorted({*sign_in.methods, "otp", MULTIPLE})
        text = (
            "An authenticator application was added to it, and the sessions that a password "
            "alone opened were ended."
        )
        return factor_added(ctx, db, account, text, request, later)


def factor_added(
    ctx: Context,
    db: Session,
    account: Account,
    text: str,
    request: str,
    later: BackgroundTasks,
) -> Response:
    """With the first factor come the codes that replace it when it is lost.

    The sessions that a password alone opened end: the factor is there to stop them.
    """
    db.flush()
    end_all(ctx.service, db, account.id, without=MULTIPLE)
    warn(ctx, later, db, account, text)
    response: Response = redirect(after(request))
    if not count_codes(db, account):
        codes = accounts.new_recovery_codes(ctx.service, db, account)
        response = page(ctx, "recovery-codes.html", codes=codes, then=after(request))
    ctx.remember_browser(response, account, strong=True)
    return response


@router.post("/account/authenticator/remove")
def remove_authenticator(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    ctx.form(content)
    with ctx.service.sessions.begin() as db:
        _, account = recent(ctx, db)
        account.totp = account.totp_added_at = None
        if refusal := still_needed(ctx, db, account):
            return refusal
        ctx.service.record(db, "authenticator-removed", account.id, address=ctx.address)
        factor_removed(ctx, db, account, "Its authenticator was removed.", later)
    return redirect("/account")


def still_needed(ctx: Context, db: Session, account: Account) -> Response | None:
    """Nothing changes when that was the last factor and somebody needs one."""
    db.flush()
    if accounts.has_second_factor(db, account):
        return None
    name = factors.kept_by(ctx.service, db, account)
    if name is None:
        return None
    db.rollback()
    text = f"{name} needs a second factor: add another one before you remove this one."
    return page(ctx, "error.html", 400, message=text)


def factor_removed(
    ctx: Context, db: Session, account: Account, text: str, later: BackgroundTasks
) -> None:
    """The recovery codes replace a factor: they go away with the last one."""
    db.flush()
    if not accounts.has_second_factor(db, account):
        query = delete(RecoveryCode).where(RecoveryCode.account_id == account.id)
        db.execute(query)
    warn(ctx, later, db, account, text)


@router.post("/account/recovery-codes")
def recovery_codes(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    ctx.form(content)
    with ctx.service.sessions.begin() as db:
        _, account = recent(ctx, db)
        if not accounts.has_second_factor(db, account):
            return redirect("/account")
        codes = accounts.new_recovery_codes(ctx.service, db, account)
        warn(ctx, later, db, account, "It has new recovery codes: the others stopped.")
        return page(ctx, "recovery-codes.html", codes=codes, then="/account")


@router.post("/account/passkeys")
def add_passkey(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    form = ctx.form(content)
    request, _ = read_request(ctx, form.get("request", ""))
    service, cookie = ctx.service, ctx.cookie(ATTEMPT)
    with service.sessions.begin() as db:
        sign_in, account = recent(ctx, db, request)
        attempt = accounts.take_attempt(service, db, cookie, accounts.ADD_PASSKEY)
        credential, name = read_credential(form), form.get("name", "")
        if attempt and passkeys.create(service, db, account, attempt, credential, name):
            sign_in.methods = sorted({*sign_in.methods, "pop", "user", MULTIPLE})
            text = (
                "A passkey was added to it, and the sessions that a password alone opened were "
                "ended."
            )
            return factor_added(ctx, db, account, text, request, later)
    return show_account(ctx, error="This passkey was not accepted.")


@router.post("/account/passkeys/remove")
def remove_passkey(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    form = ctx.form(content)
    with ctx.service.sessions.begin() as db:
        _, account = recent(ctx, db)
        passkey = db.get(Passkey, read_id(form.get("passkey")))
        if passkey and passkey.account_id == account.id:
            db.delete(passkey)
            if refusal := still_needed(ctx, db, account):
                return refusal
            ctx.service.record(db, "passkey-removed", account.id, address=ctx.address)
            factor_removed(ctx, db, account, "A passkey was removed.", later)
    return redirect("/account")


@router.get("/account/tokens")
def tokens_page(ctx: Ctx) -> Response:
    with ctx.service.sessions.begin() as db:
        _, account = recent(ctx, db)
        return show_new_token(ctx, db, account)


def show_new_token(
    ctx: Context, db: Session, account: Account, error: str = ""
) -> Response:
    """One form for each service: its rights are not the ones of another."""
    service = ctx.service
    choices = [
        (item, sorted(item.token_scopes), roles_of(service, db, account.id, item.id))
        for item in personal_tokens.accepting(service)
    ]
    return page(
        ctx,
        "tokens.html",
        400 if error else 200,
        choices=choices,
        longest=service.settings.personal_token_days,
        error=error,
    )


@router.post("/account/tokens")
def make_token(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    form = ctx.form(content)
    service = ctx.service
    days = form.get("days", "")
    wanted = personal_tokens.Wanted(
        name=form.get("name", "").strip(),
        audience=form.get("audience", ""),
        # A box of the form each: a parameter is never repeated.
        scopes=frozenset(k[6:] for k in form if k.startswith("scope.")),
        roles=frozenset(k[5:] for k in form if k.startswith("role.")),
        days=int(days) if days.isascii() and days.isdigit() and len(days) < 4 else 0,
    )
    with service.sessions.begin() as db:
        _, account = recent(ctx, db)
        if error := personal_tokens.refusal(service, db, account, wanted):
            return show_new_token(ctx, db, account, error)
        token = personal_tokens.create(service, db, account, wanted)
        known = service.settings.clients.get(wanted.audience)
        name = known.name if known else wanted.audience
        text = f"A personal token was made for {name}, for {wanted.days} days."
        warn(ctx, later, db, account, text)
    return page(ctx, "token.html", token=token, name=name, days=wanted.days)


@router.post("/account/tokens/remove")
def remove_token(ctx: Ctx, content: Body) -> Response:
    """Without a recent sign-in: to take a right back must be easy."""
    form = ctx.form(content)
    with ctx.service.sessions.begin() as db:
        _, account = mine(ctx, db)
        chosen = form.get("token")
        one = None if chosen == "all" else read_id(chosen)
        personal_tokens.remove(ctx.service, db, account.id, one)
    return redirect("/account")


@router.post("/account/applications/remove")
def remove_consent(ctx: Ctx, content: Body) -> Response:
    """Takes the consent back, with every token that the application has."""
    form = ctx.form(content)
    name = form.get("client", "")
    with ctx.service.sessions.begin() as db:
        _, account = mine(ctx, db)
        db.execute(
            delete(Consent).where(
                Consent.account_id == account.id, Consent.client_id == name
            )
        )
        take_back(ctx.service, db, account.id, name)
        ctx.service.record(db, "consent-removed", account.id, address=ctx.address)
    return redirect("/account")


@router.post("/account/export")
def export(ctx: Ctx, content: Body) -> JSONResponse:
    ctx.form(content)
    with ctx.service.sessions.begin() as db:
        _, account = recent(ctx, db)
        ctx.service.record(db, "account-exported", account.id, address=ctx.address)
        headers = {
            "Content-Disposition": 'attachment; filename="account.json"',
            "Cache-Control": "no-store",
        }
        return JSONResponse(accounts.export(db, account), headers=headers)


@router.post("/account/delete")
def delete_account(ctx: Ctx, content: Body, later: BackgroundTasks) -> Response:
    form = ctx.form(content)
    service = ctx.service
    with service.sessions.begin() as db:
        _, account = recent(ctx, db)
        known = addresses.emails(db, account)
        confirmed = accounts.read_email(form.get("email", "")) == account.email
        if confirmed:
            accounts.remove(service, db, account)
    if not confirmed:
        return show_account(ctx, error="Type the email address of this account.")
    for email in known:
        message = accounts.Message(email, texts.deleted(service.settings))
        write(ctx, later, message)
    response = page(ctx, "done.html", purpose="deleted")
    drop_cookie(response, SESSION)
    return response
