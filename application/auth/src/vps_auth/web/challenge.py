# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""The page of an application of ours asks for the password itself.

OAuth 2.0 for First-Party Applications, draft 04: its server brings what the person typed, and
gets a code, that it exchanges as after a redirection. Only an application that the settings
declare for it, with its secret. The limits, the signs of an attack, the second factor and the
audit log are the ones of our pages: this only reads and answers in another way.
"""

import hmac
import re
from dataclasses import replace
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from vps_auth import accounts, addresses, passkeys, passwords
from vps_auth.grants import give_code
from vps_auth.models import Account
from vps_auth.protocol.authorization import AuthorizationRequest, check_trusted
from vps_auth.protocol.clients import Client, digest
from vps_auth.protocol.errors import ProtocolError
from vps_auth.protocol.parameters import decode
from vps_auth.protocol.tokens import MULTIPLE
from vps_auth.service import LINK_ADDRESS
from vps_auth.sign_ins import start_elsewhere
from vps_auth.web.context import (
    KNOWN,
    PLACE,
    UNKNOWN,
    Body,
    Context,
    Ctx,
    Person,
    describe,
    read_address,
)
from vps_auth.web.pages import ask_to_sign_up, count_codes, finish_link, warn
from vps_auth.web.protocol import SECRET, needs_factor, oauth_error, read_client_call

router = APIRouter()
# What the page of the application keeps for us, as our cookies: KNOWN, then PLACE.
KEPT_THERE = re.compile(r"([A-Za-z0-9_.-]{1,600})~([A-Za-z0-9-]{1,200})")
LONGEST_AGENT = 500


def read_person(parameters: dict[str, str]) -> Person | None:
    """Who types, as the application says it. Only believed once it proved who it is."""
    address = read_address(parameters.get("client_address", ""))
    if address == UNKNOWN:
        return None
    kept = KEPT_THERE.fullmatch(parameters.get("known_browser", ""))
    cookies = {KNOWN: kept[1], PLACE: kept[2]} if kept else {}
    agent = parameters.get("user_agent", "")[:LONGEST_AGENT]
    return Person(address, describe(agent), cookies)


def for_person(ctx: Context, content: bytes) -> Context:
    """For the lines, before anything is done: a person counts for one, and not the server that
    everybody comes through. Without the right secret, who calls is the one that counts."""
    name = ctx.calling(content)
    client = ctx.service.settings.clients.get((name or "").removeprefix("client "))
    if name is None or client is None or not client.authorization_challenge:
        return ctx
    person = read_person(decode(content.decode("ascii")))
    return replace(ctx, person=person) if person else ctx


def read_call(ctx: Context, content: bytes) -> tuple[Context, Client, dict[str, str]]:
    client, parameters = read_client_call(ctx, content)
    if not client.authorization_challenge:
        raise ProtocolError("unauthorized_client", "not for this client")
    person = read_person(parameters)
    if person is None:
        # Else everybody would count for one, and one of them would stop the others.
        raise ProtocolError("invalid_request", "client_address is required")
    return replace(ctx, person=person), client, parameters


def kept_there(ctx: Context, account: Account, strong: bool = False) -> str:
    """What the application gives back at the next sign-in of this browser."""
    return f"{ctx.known_value(account, strong)}~{ctx.place_value(account)}"


def answer(status: int, error: str, **more: Any) -> JSONResponse:
    return JSONResponse({"error": error, **more}, status, SECRET)


def to_web() -> JSONResponse:
    """Draft 04, 5.2.2.1.1: our own pages must see this person."""
    return answer(403, "redirect_to_web")


@router.post("/authorize-challenge")
def sign_in(ctx: Ctx, content: Body) -> JSONResponse:
    try:
        ctx, client, parameters = read_call(ctx, content)
        clients = ctx.service.settings.clients
        asked = check_trusted(parameters, client, "", clients)
    except ProtocolError as error:
        return oauth_error(error)
    if asked.prompts & {"none", "consent"} or asked.id_token_hint:
        # Each sign-in is a new one here: the other prompts, and max_age, are satisfied.
        return to_web()
    if session := parameters.get("auth_session"):
        return check_code(ctx, asked, session, parameters.get("otp", ""))
    password = parameters.get("password", "")
    if "username" not in parameters or not password:
        return answer(400, "invalid_request")
    email = accounts.read_email(parameters["username"])
    return check_password(ctx, asked, email, password)


def bound_to(asked: AuthorizationRequest) -> bytes:
    """An unfinished sign-in only goes on for the same application, and the same request."""
    return digest(f"{asked.client.id} {asked.code_challenge}").encode()


def check_password(
    ctx: Context, asked: AuthorizationRequest, email: str | None, password: str
) -> JSONResponse:
    service, found = ctx.service, None
    if email:
        found = accounts.check_password(
            *(service, email, password, ctx.address),
            *(ctx.known_browser, ctx.place is not None),
        )
    with service.sessions.begin() as db:
        account = accounts.still_right(db, found) if found else None
        if account is None:
            return answer(400, "invalid_credentials")
        if not accounts.has_second_factor(db, account):
            return finish(ctx, db, asked, account, ["pwd"])
        token = accounts.begin_attempt(
            service, db, accounts.CHALLENGE, account.id, bound_to(asked)
        )
        ways = {
            "authenticator": account.totp is not None,
            "recovery-code": count_codes(db, account) > 0,
            "passkey": bool(passkeys.descriptors(db, account.id)),
        }
    factors = [name for name, there in ways.items() if there]
    return answer(
        403, "insufficient_authorization", auth_session=token, factors=factors
    )


def check_code(
    ctx: Context, asked: AuthorizationRequest, token: str, typed: str
) -> JSONResponse:
    service, purpose = ctx.service, accounts.CHALLENGE
    with service.sessions() as db:
        attempt = accounts.find_attempt(service, db, token, purpose)
        same = attempt is not None and hmac.compare_digest(
            attempt.challenge or b"", bound_to(asked)
        )
        account_id = attempt.account_id if attempt and same else None
        owner = db.get(Account, account_id) if account_id else None
        known = ctx.known_browser(owner, strong=True)
    if account_id is None:
        return answer(400, "invalid_session")
    used = accounts.check_second_factor(service, account_id, typed, ctx.address, known)
    if used is None:
        return answer(400, "invalid_credentials")
    with service.sessions.begin() as db:
        # The account first, as in everything that changes it.
        account = accounts.lock_account(db, account_id)
        # Taken after the code, so that an error does not ask the password again.
        taken = accounts.take_attempt(service, db, token, purpose)
        if account is None or account.disabled_at is not None or taken is None:
            return answer(400, "invalid_session")
        if used == "recovery-code":
            left = f"One of its recovery codes was used. {count_codes(db, account)} are left."
            warn(ctx, db, account, left)
        return finish(ctx, db, asked, account, ["pwd", "otp", "mfa"])


def finish(
    ctx: Context,
    db: Session,
    asked: AuthorizationRequest,
    account: Account,
    methods: list[str],
) -> JSONResponse:
    if needs_factor(ctx, db, account, asked, methods):
        # A factor that is not there yet is added on our pages.
        return to_web()
    if not ctx.known_browser(account):
        text = (
            f"A browser that was not used before signed in, on {asked.client.name}: "
            f"{ctx.browser}, {ctx.address}."
        )
        warn(ctx, db, account, text)
    opened = start_elsewhere(
        *(ctx.service, db, account, methods, ctx.address, ctx.browser),
        asked.client.id,
    )
    content = {
        "authorization_code": give_code(ctx.service, db, asked, opened),
        "known_browser": kept_there(ctx, account, MULTIPLE in methods),
    }
    return JSONResponse(content, headers=SECRET)


# The sign-up. The draft leaves it to us: these are our pages, for the same applications.


@router.post("/authorize-challenge/sign-up")
def sign_up(ctx: Ctx, content: Body) -> JSONResponse:
    """The answer is the same for an address that has an account: only its email tells."""
    try:
        ctx, client, parameters = read_call(ctx, content)
    except ProtocolError as error:
        return oauth_error(error)
    if not ctx.service.settings.sign_up_open or not client.sign_up_uri:
        return to_web()
    email = accounts.read_email(parameters.get("email", ""))
    if email is None:
        return answer(400, "invalid_email")
    ask_to_sign_up(ctx, email, client.id)
    return JSONResponse({}, headers=SECRET)


@router.post("/authorize-challenge/link")
def use_link(ctx: Ctx, content: Body) -> JSONResponse:
    """Opens the account of a link. Without a password, only says for which address it is.

    It does not sign in, as on our page.
    """
    try:
        ctx, _, parameters = read_call(ctx, content)
    except ProtocolError as error:
        return oauth_error(error)
    service, token = ctx.service, parameters.get("token", "")
    service.throttle_address(LINK_ADDRESS, ctx.address)
    with service.sessions() as db:
        link = accounts.find_link(service, db, token)
        # The other links change an account that exists: they stay on our pages.
        if link is None or link.purpose != accounts.SIGN_UP:
            return answer(400, "invalid_link")
        email = link.email
    known = {"email": email, "shortest": passwords.SHORTEST}
    if "password" not in parameters:
        return JSONResponse(known, headers=SECRET)
    password = parameters["password"]
    if refused := passwords.refusal(password, email):
        return answer(400, "weak_password", error_description=refused, **known)
    if not finish_link(ctx, token, service.passwords.hash(password)):
        return answer(400, "invalid_link")
    with service.sessions() as db:
        owner = addresses.account_of(db, email)
    kept = kept_there(ctx, owner) if owner else ""
    return JSONResponse({**known, "known_browser": kept}, headers=SECRET)
