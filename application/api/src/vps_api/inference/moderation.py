# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What follows from the rules of use: the warnings, the suspension, and what the owner reads.

python -m vps_api.inference.moderation list
python -m vps_api.inference.moderation suspend customer@example.com
python -m vps_api.inference.moderation lift customer@example.com
"""

import logging
import os
import sys
from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from vps_api.chevetre.accounts import now
from vps_api.inference.errors import ApiError
from vps_bdd.models.chevetre import Account
from vps_bdd.models.inference import Note, Strike, Suspension

logger = logging.getLogger("uvicorn.error")

# What is counted. A word that names a person is often an honest mistake.
SERIOUS = {"minors", "sexual_content"}
# This many refusals in this time close the account, until the owner looks.
STRIKES = 5
DURING = timedelta(days=1)
# How long the refusals and the notes are kept.
KEPT = timedelta(days=365)


def strike(session: Session, account: UUID, reason: str) -> str:
    """Counts a refusal. What was asked is not written.

    Gives the address of an account that is now suspended.
    """
    session.add(Strike(account_id=account, reason=reason, created_at=now()))
    session.flush()
    recent = select(func.count()).select_from(Strike)
    recent = recent.where(
        Strike.account_id == account, Strike.created_at > now() - DURING
    )
    if (session.scalar(recent) or 0) < STRIKES or not suspend(session, account, reason):
        return ""
    logger.warning("an account is suspended: %s", reason)
    email = select(Account.email).where(Account.id == account)
    return session.scalar(email) or ""


def suspend(session: Session, account: UUID, reason: str) -> bool:
    """Says whether it was not yet."""
    one = insert(Suspension).values(account_id=account, reason=reason, created_at=now())
    one = one.on_conflict_do_nothing()
    return session.scalar(one.returning(Suspension.account_id)) is not None


def check(session: Session, account: UUID) -> None:
    if session.get(Suspension, account):
        text = "this account is suspended for the rules of use: write to the owner"
        raise ApiError(403, "account_suspended", text)


def forget(session: Session) -> None:
    session.execute(delete(Strike).where(Strike.created_at < now() - KEPT))
    session.execute(delete(Note).where(Note.created_at < now() - KEPT))


def main(arguments: list[str], session: Session) -> int:
    match arguments:
        case ["list"]:
            query = select(Account.email, Suspension).join(Suspension)
            for email, one in session.execute(query):
                print(f"suspended {one.created_at:%Y-%m-%d} {email}: {one.reason}")
            for note in session.scalars(select(Note).order_by(Note.created_at)):
                # What strangers wrote must not move the cursor of the terminal.
                print(
                    f"{note.kind} {note.created_at:%Y-%m-%d} {note.text!r} {note.contact!r}"
                )
            return 0
        case ["suspend" | "lift" as action, email]:
            account = session.scalar(select(Account.id).where(Account.email == email))
            if not account:
                print("no such account", file=sys.stderr)
                return 1
            if action == "suspend":
                suspend(session, account, "owner")
            else:
                session.execute(
                    delete(Suspension).where(Suspension.account_id == account)
                )
                session.execute(delete(Strike).where(Strike.account_id == account))
            return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    from vps_bdd.engine import create_engine, create_sessions

    with create_sessions(create_engine(os.environ)).begin() as opened:
        sys.exit(main(sys.argv[1:], opened))
