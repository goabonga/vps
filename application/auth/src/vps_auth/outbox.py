# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The emails that wait to be sent, in the database: a restart loses none.

One that tells what happened is written in the transaction of what happened: neither exists
without the other. sending.py sends them.

Each one is encrypted with the key that is not in the database. A link is made once, and every
try sends the same one: a new one for each try would end the link of a try that did arrive.
"""

import json
import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import ColumnElement, event, func, select
from sqlalchemy.orm import Session

from vps_auth.addresses import REGRET
from vps_auth.emails import Email
from vps_auth.models import WaitingEmail
from vps_auth.service import MAIL_TO, Service, mail_failed

# Later, a recovery takes nothing back any more: a warning is of no use.
LASTS = REGRET
# Until somebody looks at who the address belongs to.
ASKED_LASTS = MAIL_TO.lasts
# The ones that strangers ask for, together: the database does not fill up.
MOST_ASKED = 500
# The ones that tell, for one account: who has it cannot delay the warnings of the others.
MOST_TOLD = 100


@dataclass(frozen=True)
class Message:
    to: str
    # Whose account it is about: the email goes away with it.
    account: uuid.UUID | None
    email: Email
    # The one that is in the email. When it is used or replaced first, the email does not leave.
    link: str = ""


def put(
    service: Service, db: Session, message: Message, lasts: timedelta = LASTS
) -> None:
    """An email that tells something, in the transaction of what it tells."""
    if service.settings.mail is None:
        return
    mine = WaitingEmail.account_id == message.account, WaitingEmail.asked.is_(False)
    if message.account and count(db, *mine) >= MOST_TOLD:
        # What it tells is done all the same: its owner must be able to act.
        mail_failed("Full")
        return
    write(service, db, content_of(message), lasts, message.account)


def ask(
    service: Service,
    db: Session,
    purpose: str,
    to: str,
    account: uuid.UUID | None = None,
    link: str = "",
    client: str = "",
) -> None:
    """An email that somebody asked for, to an address that they typed.

    client: the application whose page they were on, when it was not one of ours.

    Nothing here depends on who has this address, neither the work nor the line: what the email
    says is only chosen when it is sent. account is the one that asks.
    """
    if service.settings.mail is None:
        return
    if count(db, WaitingEmail.asked.is_(True)) >= MOST_ASKED:
        mail_failed("Full")
        return
    content = {"purpose": purpose, "to": to, "link": link, "client": client}
    write(service, db, content, ASKED_LASTS, account, asked=True)


def count(db: Session, *which: ColumnElement[bool]) -> int:
    query = select(func.count()).select_from(WaitingEmail).where(*which)
    return db.scalar(query) or 0


def content_of(message: Message) -> dict[str, str]:
    return {"to": message.to, "link": message.link, **message.email._asdict()}


def seal(service: Service, name: uuid.UUID, content: dict[str, str]) -> bytes:
    return service.settings.vault.seal(json.dumps(content).encode(), f"email {name}")


def write(
    service: Service,
    db: Session,
    content: dict[str, str],
    lasts: timedelta,
    account: uuid.UUID | None,
    asked: bool = False,
) -> None:
    name, now = uuid.uuid4(), service.now()
    db.add(
        WaitingEmail(
            id=name,
            account_id=account,
            asked=asked,
            sealed=seal(service, name, content),
            written_at=now,
            next_at=now,
            expires_at=now + lasts,
        )
    )
    event.listen(db, "after_commit", lambda _: service.mail_waits.set(), once=True)
