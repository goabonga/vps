# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What an administrator does to the account of somebody else, by a command.

Nothing here opens the account of anybody, nor shows a secret."""

from sqlalchemy.orm import Session

from vps_auth import accounts, addresses, personal_tokens, texts
from vps_auth.models import Account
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
    accounts.remove_second_factors(service, db, account)
    end(service, db, account)


def forget_addresses(
    service: Service, db: Session, account: Account
) -> list[accounts.Message]:
    """Who reads them loses the way back: they are told, by these emails."""
    told = texts.closed_address(
        service.settings, accounts.moment_of(service.now()), administrator=True
    )
    left = addresses.forget(service, db, account)
    return [accounts.Message(email, told) for email in left]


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
    service.record(db, "invited")
    lasts = accounts.INVITATION_LASTS
    return accounts.new_link(service, db, purpose, email, lasts=lasts)
