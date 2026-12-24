# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The tasks of sillage, which the worker sends to itself (see schedule.py)."""

import os

from celery import shared_task

from vps_run.database import sessions
from vps_run.sillage.check import check_all, check_pending, purge
from vps_run.sillage.osv import URL, Osv
from vps_run.sillage.schedule import CHECK_ALL, CHECK_PENDING


def _osv() -> Osv:
    return Osv(os.environ.get("OSV_URL") or URL)


@shared_task(name=CHECK_PENDING, ignore_result=True, time_limit=3600)
def pending() -> None:
    """Checks the versions just uploaded, or that somebody wants to check now."""
    with _osv() as osv:
        check_pending(sessions, osv)


@shared_task(name=CHECK_ALL, ignore_result=True, time_limit=3600)
def nightly() -> None:
    """Checks every version once a night, and deletes what is not used any more."""
    with _osv() as osv:
        check_all(sessions, osv)
    purge(sessions)
