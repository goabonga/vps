# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What an administrator does to the account of somebody else, by a command or in the console.

Nothing here opens the account of anybody, nor shows a secret."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from vps_auth import accounts, addresses, outbox, personal_tokens, texts
from vps_auth.models import Account, Address, Event, Group, Membership, Passkey
from vps_auth.outbox import Message
from vps_auth.service import Refusal, Service
from vps_auth.sign_ins import end_all


def disable(service: Service, db: Session, account: Account) -> None:
    account.disabled_at = service.now()
    personal_tokens.remove(service, db, account.id)
    service.record(db, "account-disabled", account.id)
    end(service, db, account)


def enable(service: Service, db: Session, account: Account) -> None:
    account.disabled_at = None
    service.record(db, "account-enabled", account.id)


def end_sessions(service: Service, db: Session, account: Account) -> None:
    personal_tokens.remove(service, db, account.id)
    end(service, db, account)


def reset_factors(service: Service, db: Session, account: Account) -> None:
    """The person is told, at every address."""
    accounts.remove_second_factors(service, db, account)
    told = "Its second factors were removed by who administers the accounts."
    for email in addresses.emails(db, account):
        outbox.put(service, db, accounts.notice(service, account, email, told))
    end(service, db, account)


def forget_addresses(service: Service, db: Session, account: Account) -> None:
    """Who reads them loses the way back: they are told, by these emails."""
    told = texts.closed_address(
        service.settings, accounts.moment_of(service.now()), administrator=True
    )
    for email in addresses.forget(service, db, account):
        outbox.put(service, db, Message(email, account.id, told))


def end(service: Service, db: Session, account: Account) -> None:
    end_all(service, db, account.id)
    service.record(db, "sessions-ended", account.id)


def invite(
    service: Service, db: Session, email: str, administrator: bool = False
) -> str:
    """The link that opens the account. Who has it chooses the password."""
    if addresses.account_of(db, email):
        raise Refusal("this address already has an account")
    purpose = accounts.FIRST if administrator else accounts.INVITATION
    service.record(db, "invited", detail=masked(email))
    lasts = accounts.INVITATION_LASTS
    return accounts.new_link(service, db, purpose, email, lasts=lasts)


def masked(email: str) -> str:
    """Enough to know which invitation it was: the audit log has no address of a person."""
    name, _, host = email.partition("@")
    return f"{name[:1]}***@{host}"[:130]


# The list. Everything that reads the address of somebody else is here.

PAGE = 50


def address_of(account: Account) -> str:
    """The default one."""
    return account.email


def has_address_like(typed: str) -> ColumnElement[bool]:
    """A part of any address that it uses. What means something in LIKE is only a letter here."""
    used = select(Address.account_id).where(
        Address.left_at.is_(None), Address.email.icontains(typed, autoescape=True)
    )
    return Account.id.in_(used)


@dataclass(frozen=True)
class Person:
    id: UUID
    email: str
    administrator: bool
    created_at: datetime
    disabled_at: datetime | None
    second_factor: bool
    signed_in_at: datetime | None
    groups: list[str]


def search(db: Session, typed: str = "", page: int = 1) -> tuple[list[Person], bool]:
    """A page of the accounts, and whether there is another one."""
    query = select(Account).order_by(Account.email)
    if typed:
        query = query.where(has_address_like(typed))
    found = db.scalars(query.offset((page - 1) * PAGE).limit(PAGE + 1)).all()
    return describe(db, found[:PAGE]), len(found) > PAGE


def describe(db: Session, accounts: Sequence[Account]) -> list[Person]:
    ids = [account.id for account in accounts]
    passkeys = set(
        db.scalars(select(Passkey.account_id).where(Passkey.account_id.in_(ids)))
    )
    # As far as the audit log goes.
    last = select(Event.account_id, func.max(Event.at)).group_by(Event.account_id)
    last = last.where(Event.account_id.in_(ids), Event.kind == "sign-in")
    signed_in = {row[0]: row[1] for row in db.execute(last)}
    inside = select(Membership.account_id, Group.name).join(
        Group, Group.id == Membership.group_id
    )
    inside = inside.where(Membership.account_id.in_(ids)).order_by(Group.name)
    groups: dict[UUID, list[str]] = {}
    for account, name in db.execute(inside):
        groups.setdefault(account, []).append(name)
    return [
        Person(
            id=account.id,
            email=address_of(account),
            administrator=account.administrator,
            created_at=account.created_at,
            disabled_at=account.disabled_at,
            second_factor=account.totp is not None or account.id in passkeys,
            signed_in_at=signed_in.get(account.id),
            groups=groups.get(account.id, []),
        )
        for account in accounts
    ]
