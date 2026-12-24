# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Asks OSV about the components, and keeps what changed.

A component is only marked as checked once OSV answered about it. When OSV is away, the
last answers stay, with their date, and the check is done again later.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import case, delete, exists, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd.models.sillage import (
    Advisory,
    Component,
    Match,
    Run,
    Space,
    Version,
    VersionComponent,
)
from vps_run.sillage.advisory import UNKNOWN, read_advisory
from vps_run.sillage.advisory import Advisory as Read
from vps_run.sillage.osv import BATCH, Osv, OsvUnavailable

Sessions = sessionmaker[Session]
Clock = Callable[[], datetime]

logger = logging.getLogger(__name__)

# How long an outage of OSV is left alone.
PAUSE_AFTER_ERROR = timedelta(minutes=5)
# An answer that recent is not asked again when a user wants a check.
FRESH = timedelta(minutes=10)
PENDING_VERSIONS = 5
RUNS_KEPT = timedelta(days=30)
UNUSED_SPACE = timedelta(days=365)


def utc_now() -> datetime:
    return datetime.now(UTC)


def _read(osv: Osv, identifier: str) -> Read:
    """The advisory, or only its identifier: it is never hidden because of its text."""
    record = osv.advisory(identifier) or {}
    advisory = read_advisory(record) if record.get("id") == identifier else None
    return advisory or Read(identifier, [], UNKNOWN, "", "unknown", "", None, "", None)


def _fetch_advisories(
    sessions: Sessions, osv: Osv, wanted: dict[str, str]
) -> dict[str, Read]:
    """The advisories that are unknown, or that OSV changed."""
    with sessions() as session:
        rows = session.execute(
            select(Advisory.id, Advisory.modified).where(Advisory.id.in_(wanted))
        )
        known = {identifier: modified for identifier, modified in rows}
    return {
        identifier: _read(osv, identifier)
        for identifier, modified in sorted(wanted.items())
        if known.get(identifier) != modified
    }


def _save_advisories(
    session: Session, read: dict[str, Read], wanted: dict[str, str], now: datetime
) -> None:
    for identifier, advisory in read.items():
        values = asdict(advisory)
        values.update(
            id=values.pop("identifier"),
            source=advisory.source.name,
            licence=advisory.source.licence,
            modified=wanted[identifier],
        )
        statement = insert(Advisory).values(values)
        updated: dict[str, Any] = {
            name: statement.excluded[name] for name in values if name != "id"
        }
        changed = Advisory.severity != advisory.severity
        updated["previous_severity"] = case(
            (changed, Advisory.severity), else_=Advisory.previous_severity
        )
        updated["severity_changed_at"] = case(
            (changed, now), else_=Advisory.severity_changed_at
        )
        session.execute(
            statement.on_conflict_do_update(index_elements=[Advisory.id], set_=updated)
        )


def _check_batch(
    sessions: Sessions, osv: Osv, components: dict[str, int], clock: Clock
) -> None:
    """One batch: OSV is asked first, then everything is written at once."""
    answers = osv.query(list(components))
    wanted: dict[str, str] = {}
    for found in answers.values():
        wanted.update(found or {})
    read = _fetch_advisories(sessions, osv, wanted)

    now = clock()
    with sessions.begin() as session:
        _save_advisories(session, read, wanted, now)
        identifiers = sorted(components.values())
        rows = session.execute(
            select(Match.component_id, Match.advisory_id, Match.gone_at).where(
                Match.component_id.in_(identifiers)
            )
        )
        before = {(component, advisory): gone for component, advisory, gone in rows}
        current = {
            (components[purl], advisory)
            for purl, found in answers.items()
            for advisory in found or {}
        }
        added = [
            {"component_id": component, "advisory_id": advisory, "found_at": now}
            for component, advisory in sorted(current - before.keys())
        ]
        if added:
            session.execute(insert(Match).on_conflict_do_nothing(), added)
        for component, advisory in current & before.keys():
            if before[component, advisory] is not None:
                session.execute(
                    update(Match)
                    .where(
                        Match.component_id == component, Match.advisory_id == advisory
                    )
                    .values(gone_at=None, found_at=now)
                )
        refused = {components[purl] for purl, found in answers.items() if found is None}
        for component, advisory in before.keys() - current:
            # A refusal says nothing about what was found before.
            if before[component, advisory] is None and component not in refused:
                session.execute(
                    update(Match)
                    .where(
                        Match.component_id == component, Match.advisory_id == advisory
                    )
                    .values(gone_at=now)
                )
        session.execute(
            update(Component)
            .where(Component.id.in_(identifiers))
            .values(checked_at=now, refused=Component.id.in_(refused))
        )


def check_components(
    sessions: Sessions,
    osv: Osv,
    components: Sequence[tuple[int, str]],
    clock: Clock = utc_now,
) -> bool:
    """Checks the components, by batches that are kept. Says whether OSV answered."""
    done = 0
    error = ""
    try:
        for start in range(0, len(components), BATCH):
            batch = {purl: number for number, purl in components[start : start + BATCH]}
            _check_batch(sessions, osv, batch, clock)
            done += len(batch)
    except OsvUnavailable as problem:
        error = str(problem)[:200]
        logger.warning("%s", error)
    with sessions.begin() as session:
        session.add(
            Run(
                finished_at=clock(),
                components=done,
                requests=osv.requests,
                error=error,
            )
        )
    return not error


def _osv_is_away(sessions: Sessions, now: datetime) -> bool:
    with sessions() as session:
        last = session.scalar(select(Run).order_by(Run.finished_at.desc()).limit(1))
        return (
            last is not None
            and bool(last.error)
            and last.finished_at > now - PAUSE_AFTER_ERROR
        )


def check_pending(sessions: Sessions, osv: Osv, clock: Clock = utc_now) -> int:
    """Checks the versions that somebody asked for. Gives how many are done."""
    now = clock()
    with sessions() as session:
        pending = session.execute(
            select(Version.id, Version.check_requested_at)
            .where(Version.check_requested_at.is_not(None))
            .order_by(Version.check_requested_at)
            .limit(PENDING_VERSIONS)
        ).all()
    if not pending or _osv_is_away(sessions, now):
        return 0
    with sessions() as session:
        rows = session.execute(
            select(Component.id, Component.purl)
            .where(
                exists().where(
                    VersionComponent.component_id == Component.id,
                    VersionComponent.version_id.in_([row.id for row in pending]),
                ),
                or_(Component.checked_at.is_(None), Component.checked_at < now - FRESH),
            )
            .order_by(Component.id)
        )
        components = [(number, purl) for number, purl in rows]
    if components and not check_components(sessions, osv, components, clock):
        return 0
    done = clock()
    with sessions.begin() as session:
        for version, requested in pending:
            session.execute(
                update(Version)
                # Another request, for a new file, stays.
                .where(Version.id == version, Version.check_requested_at == requested)
                .values(check_requested_at=None)
            )
            session.execute(
                update(Version)
                .where(
                    Version.id == version,
                    Version.first_checked_at.is_(None),
                    Version.check_requested_at.is_(None),
                )
                .values(first_checked_at=done)
            )
    return len(pending)


def last_night(now: datetime) -> datetime:
    """When the last nightly check should have started: 01:00 UTC."""
    night = now.replace(hour=1, minute=0, second=0, microsecond=0)
    return night if night <= now else night - timedelta(days=1)


def check_all(sessions: Sessions, osv: Osv, clock: Clock = utc_now) -> int:
    """Checks every component in use that was not checked since last night.

    It runs every hour: it has nothing to do when the night went well, and goes on where it
    stopped otherwise.
    """
    now = clock()
    if _osv_is_away(sessions, now):
        return 0
    with sessions() as session:
        rows = session.execute(
            select(Component.id, Component.purl)
            .where(
                exists().where(VersionComponent.component_id == Component.id),
                Component.checked_at < last_night(now),
            )
            .order_by(Component.id)
        )
        components = [(number, purl) for number, purl in rows]
    if components:
        check_components(sessions, osv, components, clock)
    return len(components)


def purge(sessions: Sessions, clock: Clock = utc_now) -> int:
    """Deletes the spaces unused for a year, and what no version uses any more."""
    now = clock()
    with sessions.begin() as session:
        spaces = session.scalars(
            delete(Space).where(Space.used_at < now - UNUSED_SPACE).returning(Space.id)
        ).all()
        session.execute(delete(Run).where(Run.finished_at < now - RUNS_KEPT))
    with sessions.begin() as session:
        unused = (
            select(Component.id)
            .where(~exists().where(VersionComponent.component_id == Component.id))
            # An upload that takes one of them again keeps it.
            .with_for_update(skip_locked=True)
        )
        session.execute(delete(Component).where(Component.id.in_(unused)))
        session.execute(
            delete(Advisory).where(~exists().where(Match.advisory_id == Advisory.id))
        )
    return len(spaces)
