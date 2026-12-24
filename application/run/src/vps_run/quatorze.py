# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Deletes the kitchens of Quatorze that nobody opens any more."""

import os
from datetime import UTC, datetime
from typing import Any

from celery import bootsteps, shared_task
from sqlalchemy import delete

from vps_bdd.models.quatorze import Kitchen
from vps_run.database import sessions

EXPIRE = "quatorze.expire"
INTERVAL = 6 * 3600.0


@shared_task(name=EXPIRE)
def expire() -> int:
    """How many kitchens were deleted, with all that they held."""
    today = datetime.now(UTC).date()
    query = delete(Kitchen).where(Kitchen.expired(today)).returning(Kitchen.id)
    with sessions.begin() as session:
        return len(session.scalars(query).all())


class Expiry(bootsteps.StartStopStep):
    """Sends the task when the worker starts, then every six hours.

    Celery beat would be a process more for one task, which may run twice without harm.
    Without DATABASE_URL, the worker has no database to clean.
    """

    requires = ("celery.worker.consumer.tasks:Tasks",)

    def __init__(self, parent: Any, **options: Any) -> None:
        super().__init__(parent, **options)
        self.enabled = bool(os.environ.get("DATABASE_URL"))
        self.timer: Any = None

    def start(self, parent: Any) -> None:
        expire.delay()
        self.timer = parent.timer.call_repeatedly(INTERVAL, expire.delay)

    def stop(self, parent: Any) -> None:
        if self.timer:
            self.timer.cancel()
            self.timer = None
