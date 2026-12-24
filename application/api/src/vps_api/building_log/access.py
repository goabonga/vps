# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The secrets of the links. There are no accounts.

A secret holds 256 random bits: nobody can guess it, and its hash needs no salt. It is shown
once, travels in the Authorization header, and only its hash is written.
"""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy import and_, delete, exists, func, or_, select, text
from sqlalchemy.orm import Session

from vps_api.building_log.limits import Rate, hit, problem
from vps_api.database import DatabaseSession
from vps_bdd.models.building_log import Building, Entry, Expense

# The prefix lets people, and the tools that look for leaked secrets, know what they see.
EDITOR, READER = "mc_edit_", "mc_read_"

# A mandate lasts three years at most: a building that nobody opened for that long is gone.
UNUSED = timedelta(days=3 * 365)
# The examples, and the buildings where nothing was ever written.
SHORT = timedelta(days=7)

READS = Rate(6000, 3600)
WRITES = Rate(1200, 3600)
MAX_BYTES = 2 * 1024**3


def new_secret(prefix: str) -> tuple[str, bytes]:
    """A secret, and the hash to keep."""
    secret = prefix + secrets.token_urlsafe(32)
    return secret, hash_of(secret)


def hash_of(secret: str) -> bytes:
    return hashlib.sha256(secret.encode()).digest()


def now() -> datetime:
    return datetime.now(UTC)


def today() -> date:
    return now().date()


def expires_on(building: Building) -> date:
    if building.example:
        return (building.created_at + SHORT).date()
    return (building.used_at + UNUSED).date()


def purge(session: Session) -> None:
    """Deletes what is over. It runs when a building is created, and once a day when it is used."""
    empty = and_(
        func.jsonb_array_length(Building.lots) == 0,
        ~exists().where(Entry.building_id == Building.id),
        ~exists().where(Expense.building_id == Building.id),
    )
    session.execute(
        delete(Building)
        .where(
            or_(
                Building.used_at < now() - UNUSED,
                and_(Building.used_at < now() - SHORT, empty),
                and_(Building.created_at < now() - SHORT, Building.example),
            )
        )
        .execution_options(synchronize_session=False)
    )


def check_room(session: Session) -> None:
    """The disk is shared with everything else that runs on the server."""
    size = session.scalar(
        text(
            "SELECT pg_total_relation_size('building_log_building')"
            " + pg_total_relation_size('building_log_entry')"
            " + pg_total_relation_size('building_log_expense')"
        )
    )
    if (size or 0) > MAX_BYTES:
        raise problem(503, "service_full", "the service is full")


@dataclass(frozen=True)
class Opened:
    """A building, and what its link lets do."""

    building: Building
    editor: bool


def _open(request: Request, session: Session, header: str | None) -> Opened:
    scheme, _, secret = (header or "").partition(" ")
    secret = secret.strip()
    editor = secret.startswith(EDITOR)
    unknown = problem(401, "unknown_link", "this link opens nothing")
    if scheme.lower() != "bearer" or len(secret) > 100:
        raise unknown
    if not editor and not secret.startswith(READER):
        raise unknown
    column = Building.editor_hash if editor else Building.reader_hash
    building = session.scalar(select(Building).where(column == hash_of(secret)))
    if building is None or expires_on(building) <= today():
        raise unknown
    hit(request, "read", str(building.id), READS)
    if building.used_at.date() < today():
        # The day is enough, and tells less about who comes when.
        building.used_at = now().replace(hour=0, minute=0, second=0, microsecond=0)
        session.flush()
        purge(session)
        session.commit()
    return Opened(building, editor)


Authorization = Annotated[str | None, Header(include_in_schema=False)]


def open_for_reading(
    request: Request, session: DatabaseSession, authorization: Authorization = None
) -> Opened:
    return _open(request, session, authorization)


def open_for_writing(
    request: Request, session: DatabaseSession, authorization: Authorization = None
) -> Building:
    """The building of an editor. Its row is locked: one write at a time, so its limits hold."""
    opened = _open(request, session, authorization)
    if not opened.editor:
        raise problem(403, "read_only", "this link only lets read")
    hit(request, "write", str(opened.building.id), WRITES)
    check_room(session)
    building = session.scalar(
        select(Building)
        .where(Building.id == opened.building.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if building is None:
        raise problem(401, "unknown_link", "this link opens nothing")
    return building


Reading = Annotated[Opened, Depends(open_for_reading)]
Writing = Annotated[Building, Depends(open_for_writing)]
