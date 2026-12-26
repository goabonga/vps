# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The pages of the people: who has an account, and what an administrator can do about it.

Never a password, a secret or a token, and nobody acts in the name of somebody else. What only
a command does: making an administrator, and removing the second factors of one."""

from collections.abc import Callable
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vps_auth import accounts, addresses, people, texts
from vps_auth.console.access import Con, Console
from vps_auth.groups import roles_of
from vps_auth.models import Account, Passkey, PersonalToken, RecoveryCode, SignIn
from vps_auth.service import MAIL_TO, Refusal, Service
from vps_auth.web.pages import write

router = APIRouter()


def show_list(console: Console, typed: str, page: int, message: str = "") -> Response:
    with console.reading() as db:
        found, more = people.search(db, typed, page)
    return console.page(
        "people.html",
        found=found,
        more=more,
        typed=typed,
        number=page,
        message=message,
        mail=console.ctx.service.settings.mail is not None,
    )


@router.get("/people")
def show_first(console: Con) -> Response:
    return show_list(console, "", 1)


@router.post("/people")
def search(console: Con) -> Response:
    """It changes nothing. A form, so that no address is in the log of a proxy."""
    typed, page = console.form.get("typed", "").strip(), console.form.get("page", "1")
    if not (page.isascii() and page.isdigit() and len(page) < 6 and int(page)):
        raise HTTPException(400, "There is no such page.")
    return show_list(console, typed, int(page))


def look(db: Session, name: str) -> Account:
    try:
        account = db.get(Account, UUID(name))
    except ValueError:
        account = None
    if account is None:
        raise HTTPException(404, "There is no such account.")
    return account


@router.get("/people/{name}")
def show(console: Con, name: str) -> Response:
    service = console.ctx.service
    with console.reading() as db:
        account = look(db, name)
        person = people.describe(db, [account])[0]
        clients = dict(service.settings.clients.items())
        roles = {
            client.name: roles_of(service, db, account.id, id)
            for id, client in sorted(clients.items())
        }
        counts = {
            model: db.scalar(select(func.count()).where(model.account_id == account.id))
            for model in (Passkey, SignIn, PersonalToken, RecoveryCode)
        }
        authenticator = account.totp is not None
        others = addresses.emails(db, account)[1:]
        former = [left.email for left in addresses.former(service, db, account)]
    return console.page(
        "person.html",
        person=person,
        roles={name: found for name, found in roles.items() if found},
        authenticator=authenticator,
        others=others,
        former=former,
        passkeys=counts[Passkey],
        sessions=counts[SignIn],
        tokens=counts[PersonalToken],
        codes=counts[RecoveryCode],
        myself=account.id == console.who.id,
    )


@router.post("/people/invite")
def invite(console: Con) -> Response:
    """The link goes to the address, and is not shown: who has it opens the account."""
    email = accounts.read_email(console.form.get("email", ""))
    if email is None:
        raise Refusal("this is not an email address")
    settings = console.ctx.service.settings
    if settings.mail is None:
        raise Refusal("this service sends no email: use the command")
    console.ctx.service.throttle(MAIL_TO, accounts.INVITATION, email)
    with console.changing() as (service, db):
        link = people.invite(service, db, email)
        console.tell(db, f"{email} was invited to open an account.")
        message = accounts.Message(email, texts.invitation(settings, link))
        write(console.ctx, console.later, message)
    return show_list(console, "", 1, f"An invitation was sent to {email}.")


def act(
    console: Console,
    name: str,
    title: str,
    said: Callable[[Session, Account], str],
    change: Callable[[Service, Session, Account], object],
    done: str,
    myself: bool = False,
    administrator: bool = True,
) -> Response:
    """One change of the account of somebody else.

    done: what every administrator is told by email, before the change: who is disabled is
    told too.
    """
    with console.changing() as (service, db):
        look(db, name)
        account = accounts.lock_account(db, UUID(name))
        if account is None:
            raise HTTPException(404, "There is no such account.")
        if account.id == console.who.id and not myself:
            raise Refusal("this is your own account: use its page, or a command")
        if account.administrator and not administrator:
            raise Refusal("only a command does this to an administrator")
        email = people.address_of(account)
        words = [said(db, account)]
        if not console.accepts(words):
            return console.confirm(f"{title} {email}?", words, f"/people/{name}")
        console.tell(db, f"{done} {email}.")
        change(service, db, account)
    return console.done(f"/people/{name}")


def what_it_uses(db: Session, account: Account) -> str:
    sessions = select(func.count()).where(SignIn.account_id == account.id)
    tokens = select(func.count()).where(PersonalToken.account_id == account.id)
    return (
        f"{db.scalar(sessions)} sessions end, in every application, and "
        f"{db.scalar(tokens)} personal tokens are removed."
    )


@router.post("/people/{name}/disable")
def disable(console: Con, name: str) -> Response:
    return act(
        console,
        name,
        "Disable the account of",
        lambda db, account: (
            f"Nobody signs in to it. {what_it_uses(db, account)}"
            + (
                " It is an administrator: only a command enables it again."
                if account.administrator
                else ""
            )
        ),
        people.disable,
        "An account was disabled:",
    )


@router.post("/people/{name}/enable")
def enable(console: Con, name: str) -> Response:
    return act(
        console,
        name,
        "Enable the account of",
        lambda *_: (
            "They can sign in again. Their groups and their second factors are the "
            "ones of before."
        ),
        people.enable,
        "An account was enabled again:",
        administrator=False,
    )


@router.post("/people/{name}/sign-out")
def sign_out(console: Con, name: str) -> Response:
    return act(
        console,
        name,
        "End the sessions of",
        what_it_uses,
        people.end_sessions,
        "The sessions of an account were ended:",
        myself=True,
    )


@router.post("/people/{name}/reset-factors")
def reset_factors(console: Con, name: str) -> Response:
    def change(service: Service, db: Session, account: Account) -> None:
        people.reset_factors(service, db, account)
        told = "Its second factors were removed by who administers the accounts."
        for email in addresses.emails(db, account):
            message = accounts.notice(service, email, told)
            write(console.ctx, console.later, message)

    return act(
        console,
        name,
        "Remove the second factors of",
        lambda *_: (
            "Their password alone opens the account, until they add another one. "
            "Their sessions end. Check first that it is them who ask."
        ),
        change,
        "The second factors of an account were removed:",
        administrator=False,
    )


@router.post("/people/{name}/forget-addresses")
def forget_addresses(console: Con, name: str) -> Response:
    def said(db: Session, account: Account) -> str:
        left = addresses.former(console.ctx.service, db, account)
        return (
            "These addresses do not give the account back any more: "
            f"{', '.join(one.email for one in left) or 'none'}. Check first that it is the "
            "owner who asks, and not who took the account."
        )

    def change(service: Service, db: Session, account: Account) -> None:
        for message in people.forget_addresses(service, db, account):
            write(console.ctx, console.later, message)

    return act(
        console,
        name,
        "Forget the former addresses of",
        said,
        change,
        "The former addresses of an account were forgotten:",
        administrator=False,
    )
