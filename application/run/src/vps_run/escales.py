# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The daily tasks of the upgrade routes."""

import logging
import time
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from celery import shared_task
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import CursorResult

from vps_bdd.models.escales import STACK_KEPT, EscalesFeed, EscalesStack
from vps_escales.plan import is_old
from vps_escales.route import Road
from vps_escales.rules import Application, catalogue
from vps_escales.versions import Version
from vps_run import releases
from vps_run.database import sessions

logger = logging.getLogger(__name__)

RELEASES = "vps-run.escales.releases"
FORGET = "vps-run.escales.forget"

# A second run on the same day asks nothing, whoever starts it.
AGAIN = timedelta(hours=20)
# Between two requests.
PAUSE = 2.0


@shared_task(name=RELEASES)
def look_for_releases() -> dict[str, str]:
    """Writes the newest version of each line, and says which rules have to be read again.

    An application whose source fails keeps what was known, and does not stop the others.
    """
    report = {}
    for application in catalogue().values():
        if application.feed is None:
            continue
        try:
            report[application.id] = _look(application)
        except releases.FeedError as error:
            logger.warning("releases of %s: %s", application.id, error)
            report[application.id] = "failed"
    return report


def _look(application: Application) -> str:
    now = datetime.now(UTC)
    with sessions() as session:
        feed = session.get(EscalesFeed, application.id)
        if feed and feed.checked_at > now - AGAIN:
            return "recent"
        known = list(map(Version.parse, feed.latest)) if feed else []
        etag = feed.etag if feed else None
    # No connection is held while the source answers.
    time.sleep(PAUSE)
    found, etag = releases.look(application, etag)
    road = Road.of(application, [*known, *(found or [])])
    row = {"latest": list(map(str, road.newest)), "etag": etag, "checked_at": now}
    with sessions.begin() as session:
        statement = insert(EscalesFeed).values(application=application.id, **row)
        session.execute(
            statement.on_conflict_do_update(
                index_elements=[EscalesFeed.application], set_=row
            )
        )
    if road.unread:
        lines = ", ".join(str(road.line(version)) for version in road.unread)
        logger.warning("%s: nobody read the notes of %s", application.name, lines)
    if old := [r.id for r in application.rules() if is_old(r.verified_on, now.date())]:
        logger.warning("%s: %d rules are old", application.name, len(old))
    return "same" if found is None else "read"


@shared_task(name=FORGET)
def forget_stacks() -> int:
    """Deletes the stacks that nobody opened for a long time, and counts them."""
    with sessions.begin() as session:
        limit = datetime.now(UTC) - STACK_KEPT
        old = delete(EscalesStack).where(EscalesStack.used_at < limit)
        return cast("CursorResult[Any]", session.execute(old)).rowcount
