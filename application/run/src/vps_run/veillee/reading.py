# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Keeps the open calls for tenders of the BOAMP, and what corrects or cancels them."""

import logging
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd.models.veillee import VeilleeNotice, VeilleeReading, VeilleeSpace
from vps_run.veillee.boamp import Boamp, BoampUnavailable, text
from vps_run.veillee.notice import correction_of, linked, read

logger = logging.getLogger(__name__)

# The BOAMP comes out twice a day.
EVERY = timedelta(hours=6)
# A reading that did not end was interrupted: another one may start.
AT_MOST = timedelta(minutes=50)
# The days that are read again, for what was published late.
AGAIN = timedelta(days=3)
# How far back the first reading looks for corrections.
FIRST = timedelta(days=60)
KEPT = timedelta(days=30)
# A space that nobody opened for this long is deleted.
FORGOTTEN = timedelta(days=180)

# Works, and the two trades of services that small firms ask about.
SERVICES = ("Espaces verts", "Nettoyage de locaux")
SCOPE = (
    '(type_marche="TRAVAUX" or '
    + " or ".join(f"descripteur_libelle={text(name)}" for name in SERVICES)
    + ")"
)
FIELDS = (
    "idweb,objet,nature,etat,code_departement,dateparution,datelimitereponse,"
    "nomacheteur,annonce_lie,donnees"
)


def claim(session: Session, now: datetime) -> bool:
    """Whether a reading is due, and this one is the one that does it."""
    session.execute(
        insert(VeilleeReading)
        .values(id=1, tried_at=now - AT_MOST)
        .on_conflict_do_nothing()
    )
    claimed = session.scalar(
        update(VeilleeReading)
        .where(
            VeilleeReading.tried_at <= now - AT_MOST,
            or_(
                VeilleeReading.done_at.is_(None), VeilleeReading.done_at <= now - EVERY
            ),
        )
        .values(tried_at=now)
        .returning(VeilleeReading.id)
    )
    return claimed is not None


def keep(session: Session, record: dict[str, Any]) -> bool:
    """Writes a call for tenders, and closes the one that it replaces."""
    earlier = linked(record)
    if record.get("etat") == "ANNULATION":
        close(session, earlier, str(record.get("idweb")))
        return False
    notice = read(record)
    if notice is None or notice.deadline is None:
        return False
    values = asdict(notice)
    replaces = values.pop("replaces")
    known = insert(VeilleeNotice).values(**values)
    # What was added since, and the date of the first reading, stay.
    session.execute(
        known.on_conflict_do_update(
            index_elements=["id"],
            set_={name: known.excluded[name] for name in values if name != "id"},
        )
    )
    close(session, [each for each in replaces if each != notice.id], notice.id)
    return True


def close(session: Session, notices: list[str], by: str) -> None:
    if notices:
        session.execute(
            update(VeilleeNotice)
            .where(VeilleeNotice.id.in_(notices))
            .values(closed_by=by[:16])
        )


def correct(session: Session, record: dict[str, Any]) -> None:
    """Adds a correction to the notices that it is about, or closes them."""
    if record.get("nature") == "ANNULATION":
        close(session, linked(record), str(record.get("idweb")))
        return
    correction = correction_of(record)
    if correction is None:
        return
    for notice in session.scalars(
        select(VeilleeNotice).where(VeilleeNotice.id.in_(linked(record)))
    ):
        known = {item.get("notice") for item in notice.corrections}
        if correction["notice"] not in known:
            notice.corrections = [*notice.corrections, dict(correction)][-20:]


def forget(session: Session, now: datetime) -> None:
    session.execute(delete(VeilleeNotice).where(VeilleeNotice.deadline < now - KEPT))
    session.execute(delete(VeilleeSpace).where(VeilleeSpace.seen_at < now - FORGOTTEN))


def _day(day: date) -> str:
    return f"date'{day.isoformat()}'"


def update_notices(
    sessions: sessionmaker[Session],
    connect: Callable[[], Boamp] = Boamp,
    now: datetime | None = None,
) -> int | None:
    """Reads what is new. The number of notices, nothing when no reading is due."""
    now = now or datetime.now(UTC)
    with sessions.begin() as session:
        forget(session, now)
        if not claim(session, now):
            return None
        since = session.scalar(select(VeilleeReading.read_until))
    open_ones = (
        f'{SCOPE} and nature="APPEL_OFFRE" and datelimitereponse >= '
        f"{_day(now.date() - timedelta(days=1))}"
    )
    if since:
        open_ones += f" and dateparution >= {_day(since - AGAIN)}"
    first = since - AGAIN if since else now.date() - FIRST
    changes = (
        f'{SCOPE} and nature in ("RECTIFICATIF", "ANNULATION") '
        f"and dateparution >= {_day(first)}"
    )
    count = 0
    problem = ""
    try:
        with connect() as boamp:
            for page in boamp.records(open_ones, FIELDS):
                with sessions.begin() as session:
                    count += sum(keep(session, record) for record in page)
            for page in boamp.records(changes, FIELDS):
                with sessions.begin() as session:
                    for record in page:
                        correct(session, record)
    except BoampUnavailable as error:
        problem = str(error)[:200]
        logger.warning("the BOAMP could not be read: %s", problem)
    done = {} if problem else {"done_at": now, "read_until": now.date()}
    with sessions.begin() as session:
        session.execute(update(VeilleeReading).values(problem=problem, **done))
    return count
