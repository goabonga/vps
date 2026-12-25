# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The task that reads the tags and writes a round."""

import os
from datetime import UTC, datetime, timedelta

from celery import shared_task
from celery.utils.log import get_task_logger

from vps_run.database import sessions
from vps_run.greffier.actions import followed_actions
from vps_run.greffier.clock import READ
from vps_run.greffier.git import read_all
from vps_run.greffier.note import signing_key
from vps_run.greffier.register import Refused, check_key, last_round, write_round

logger = get_task_logger(__name__)
# A little less than an hour: the clock asks every 5 minutes.
EVERY = timedelta(minutes=57)


@shared_task(name=READ, ignore_result=True)
def read() -> None:
    """Reads the tags of every action, when the last round is an hour old."""
    key = signing_key(os.environ)
    started = datetime.now(UTC).replace(microsecond=0)
    try:
        # Nothing stays open while the tags are read, which takes minutes.
        with sessions() as session:
            previous = last_round(session)
            if previous and started - previous < EVERY:
                return
            check_key(session, key)
        readings = read_all(followed_actions())
        ended = datetime.now(UTC).replace(microsecond=0)
        with sessions.begin() as session:
            size = write_round(session, readings, started, ended, key)
    except Refused as error:
        logger.error("no round: %s", error)
        return
    if key.temporary:
        logger.warning("GREFFIER_SIGNING_KEY is not set: a temporary key signs the log")
    for reading in readings:
        if reading.failure:
            logger.warning("%s was not read: %s", reading.action, reading.failure)
    logger.info("the log has %d entries", size)
