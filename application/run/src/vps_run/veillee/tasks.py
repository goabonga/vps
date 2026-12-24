# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The task of veillée."""

from celery import shared_task

from vps_run.database import sessions
from vps_run.veillee.reading import update_notices
from vps_run.veillee.schedule import UPDATE


@shared_task(name=UPDATE, ignore_result=True)
def update() -> None:
    """Reads the new notices of the BOAMP, when it is time to."""
    update_notices(sessions)
