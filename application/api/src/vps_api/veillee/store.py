# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the routes read and write in the database."""

from datetime import UTC, datetime, timedelta
from typing import cast

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from vps_api.veillee.places import departments_within, spots
from vps_api.veillee.profile import Profile
from vps_api.veillee.sort import WIDER, Answer, Open, sort_all
from vps_bdd.models.veillee import (
    Content,
    VeilleeChoice,
    VeilleeNotice,
    VeilleeReading,
    VeilleeSpace,
)

# Coming back within this time is the same visit: what is new stays new.
VISIT = timedelta(hours=6)
MAX_SPACES = 5000


class Reading(BaseModel):
    """How old the notices are: a list that is not fresh must say so."""

    done_at: datetime | None = None
    failing: bool = False


def reading_of(session: Session) -> Reading:
    row = session.get(VeilleeReading, 1)
    if row is None:
        return Reading()
    return Reading(done_at=row.done_at, failing=bool(row.problem))


def sort_for(
    session: Session, profile: Profile, new_since: datetime | None = None
) -> Answer:
    now = datetime.now(UTC)
    # Yesterday's too: a correction may have moved the date.
    is_open = (
        VeilleeNotice.closed_by.is_(None),
        VeilleeNotice.deadline > now - timedelta(days=1),
    )
    everywhere = session.scalar(select(func.count()).where(*is_open)) or 0
    around = departments_within(spots()[profile.postcode], int(WIDER * profile.radius))
    rows = session.scalars(
        select(VeilleeNotice).where(*is_open, VeilleeNotice.departments.overlap(around))
    )
    notices = [
        Open(
            id=row.id,
            title=row.title,
            buyer=row.buyer,
            published=row.published,
            deadline=row.deadline,
            departments=row.departments,
            content=cast(Content, row.content),
            corrections=row.corrections,
            new=new_since is not None and row.read_at > new_since,
        )
        for row in rows
    ]
    return sort_all(notices, profile, everywhere, now)


def space_of(session: Session, key_hash: bytes) -> VeilleeSpace | None:
    return session.scalar(select(VeilleeSpace).where(VeilleeSpace.key_hash == key_hash))


def visit(space: VeilleeSpace) -> None:
    now = datetime.now(UTC)
    if now - space.seen_at > VISIT:
        space.new_since = space.seen_at
    space.seen_at = now


def choices_of(session: Session, space: VeilleeSpace) -> dict[str, str]:
    rows = session.scalars(
        select(VeilleeChoice).where(VeilleeChoice.space_id == space.id)
    )
    return {row.notice_id: row.choice for row in rows}


def choose(session: Session, space: VeilleeSpace, notice: str, choice: str) -> bool:
    """Whether the notice exists. An empty choice forgets the previous one."""
    if session.get(VeilleeNotice, notice) is None:
        return False
    if not choice:
        if row := session.get(VeilleeChoice, (space.id, notice)):
            session.delete(row)
        return True
    values = {"space_id": space.id, "notice_id": notice, "choice": choice}
    session.execute(
        insert(VeilleeChoice)
        .values(**values)
        .on_conflict_do_update(
            index_elements=["space_id", "notice_id"],
            set_={"choice": choice, "chosen_at": func.now()},
        )
    )
    return True
