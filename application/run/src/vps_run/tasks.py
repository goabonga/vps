# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The tasks of the worker."""

from celery import shared_task

from vps_run import __version__

VERSION = "vps-run.version"


@shared_task(name=VERSION)
def version() -> dict[str, str]:
    """Name and version of the worker that takes the tasks of the queue."""
    return {"name": "vps-run", "version": __version__}
