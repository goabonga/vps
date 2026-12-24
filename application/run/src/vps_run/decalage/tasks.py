# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The task of décalage, which the worker sends to itself (see schedule.py)."""

import logging
import os
from datetime import UTC, datetime

from celery import shared_task

from vps_run.database import sessions
from vps_run.decalage.schedule import REFRESH
from vps_run.decalage.tempo import (
    URL,
    TempoUnavailable,
    download,
    parse,
    purge,
    store,
)

logger = logging.getLogger(__name__)


@shared_task(name=REFRESH, ignore_result=True, time_limit=300)
def refresh() -> None:
    """Deletes the old summaries, then reads the colours of the days."""
    with sessions.begin() as session:
        purge(session)
    try:
        text = download(os.environ.get("TEMPO_URL") or URL)
        days = parse(text, datetime.now(UTC).date())
    except TempoUnavailable as error:
        # The next time may be the good one: the days already known stay.
        logger.warning("the tempo days were not read: %s", error)
        return
    with sessions.begin() as session:
        store(session, days)
    logger.info("%d tempo days, until %s", len(days), max(days))
