# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the routes read and write in the database."""

from datetime import UTC, datetime, timedelta
from typing import cast

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vps_api.veillee.places import departments_within, spots
from vps_api.veillee.profile import Profile
from vps_api.veillee.sort import WIDER, Answer, Open, sort_all
from vps_bdd.models.veillee import (
    Content,
    VeilleeNotice,
    VeilleeReading,
)


class Reading(BaseModel):
    """How old the notices are: a list that is not fresh must say so."""

    done_at: datetime | None = None
    failing: bool = False


def reading_of(session: Session) -> Reading:
    row = session.get(VeilleeReading, 1)
    if row is None:
        return Reading()
    return Reading(done_at=row.done_at, failing=bool(row.problem))


def sort_for(session: Session, profile: Profile) -> Answer:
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
        )
        for row in rows
    ]
    return sort_all(notices, profile, everywhere, now)
