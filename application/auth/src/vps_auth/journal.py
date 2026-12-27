# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The audit log, as the administrators read it. Nothing here changes a line, nor removes one."""

import csv
import io
import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from vps_auth.models import Account, Event
from vps_auth.people import address_of

PAGE = 50
# What an export holds at most: it is made in memory.
MOST = 10_000
# What a line can say, for the page that chooses among them.
KINDS = (
    *("account-disabled", "account-enabled", "account-exported", "account-opened"),
    *("account-removed", "application-added", "application-changed"),
    *("application-disabled", "application-enabled", "application-removed"),
    *("attack-began", "attack-ended"),
    *("authenticator-added", "authenticator-removed", "consent-given"),
    *("consent-removed", "console-entered", "console-refused", "device-accepted"),
    *("device-refused", "email-added", "email-changed", "email-removed"),
    *("everything-ended", "former-addresses-removed"),
    *("group-made", "group-removed", "group-renamed"),
    *("invited", "keys-replaced", "log-exported", "member-added", "member-removed"),
    *("passkey-added", "passkey-refused", "passkey-removed", "password-changed"),
    *("personal-token-made", "personal-token-removed", "recovery-asked"),
    *("recovery-code-used", "recovery-codes-made", "role-given", "role-taken"),
    *("second-factor-refused", "second-factors-removed", "secret-ended"),
    *("secret-replaced", "sessions-ended", "sign-in", "sign-in-refused", "sign-out"),
    *("token-reused", "token-revoked"),
)
# What a stranger can do to an account: its owner is not who did it.
ANYBODY = (
    *("passkey-refused", "recovery-asked", "second-factor-refused"),
    *("sign-in-refused", "token-reused"),
)


@dataclass(frozen=True)
class Filter:
    # Everything, or only what administrators and commands did.
    everything: bool = False
    commands: bool = False
    actor: UUID | None = None
    person: UUID | None = None
    client: str = ""
    kind: str = ""
    since: datetime | None = None
    # Not included.
    until: datetime | None = None

    def query(self) -> Select[Event]:
        found = select(Event).order_by(Event.id.desc())
        if not self.everything:
            found = found.where(
                or_(Event.source.is_not(None), Event.kind.like("console-%"))
            )
        if self.commands:
            found = found.where(Event.source == "command")
        if self.actor:
            # What somebody did to their own account has no other actor.
            alone = Event.actor_id.is_(None) & Event.source.is_(None)
            alone &= Event.kind.not_in(ANYBODY)
            mine = alone & (Event.account_id == self.actor)
            found = found.where(or_(Event.actor_id == self.actor, mine))
        if self.person:
            found = found.where(Event.account_id == self.person)
        if self.client:
            found = found.where(Event.client_id == self.client)
        if self.kind:
            found = found.where(Event.kind == self.kind)
        if self.since:
            found = found.where(Event.at >= self.since)
        if self.until:
            found = found.where(Event.at < self.until)
        return found


@dataclass(frozen=True)
class Line:
    id: int
    at: datetime
    kind: str
    # The address of an account that is still there, or its number.
    by: str
    person: str
    client: str
    address: str
    detail: str
    changes: list[tuple[str, str, str]]


def read(
    db: Session, wanted: Filter, before: int | None = None, most: int = PAGE
) -> tuple[list[Line], bool]:
    """The newest lines that match, and whether there are older ones."""
    query = wanted.query()
    if before is not None:
        query = query.where(Event.id < before)
    found = db.scalars(query.limit(most + 1)).all()
    return describe(db, found[:most]), len(found) > most


def describe(db: Session, events: Sequence[Event]) -> list[Line]:
    ids = {one for event in events for one in (event.account_id, event.actor_id) if one}
    accounts = db.scalars(select(Account).where(Account.id.in_(ids)))
    names = {account.id: address_of(account) for account in accounts}

    def name(account: UUID | None) -> str:
        return names.get(account, str(account)) if account else ""

    return [
        Line(
            id=event.id,
            at=event.at,
            kind=event.kind,
            by=who(event, name(event.actor_id or event.account_id)),
            person=name(event.account_id),
            client=event.client_id or "",
            address=event.address or "",
            detail=event.detail or "",
            changes=[
                (key, words(before), words(after))
                for key, (before, after) in sorted((event.changes or {}).items())
            ],
        )
        for event in events
    ]


def who(event: Event, name: str) -> str:
    if event.source == "command":
        return "a command"
    return "somebody" if event.kind in ANYBODY else name


def words(value: Any) -> str:
    if value in (None, "", [], {}):
        return "nothing"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, dict):
        return ", ".join(f"{key}: {text}" for key, text in sorted(value.items()))
    return ", ".join(map(str, value)) if isinstance(value, list) else str(value)


# Some spreadsheets also begin a cell after one of these, whatever separates the ones here.
FORMULA = re.compile(r"(^|[;\t\r\n])(?=[\s\"']*[=+\-@])|^(?=[\t\r])")


def cell(text: str) -> str:
    """A spreadsheet runs what begins like a formula: here, it is only text."""
    return FORMULA.sub(r"\1'", text)


def as_csv(lines: Iterable[Line]) -> str:
    content = io.StringIO()
    writer = csv.writer(content)
    writer.writerow(
        ("at", "kind", "by", "person", "application", "address", "detail", "changes")
    )
    for line in lines:
        changes = json.dumps({key: [old, new] for key, old, new in line.changes})
        writer.writerow(
            [
                line.at.isoformat(),
                *map(cell, (line.kind, line.by, line.person, line.client)),
                *map(cell, (line.address, line.detail)),
                cell(changes) if line.changes else "",
            ]
        )
    return content.getvalue()
