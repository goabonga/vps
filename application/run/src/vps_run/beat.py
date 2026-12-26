# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Touches a file while the worker listens to its queue, for the probes."""

from pathlib import Path
from typing import Any

from celery import bootsteps

from vps_run.probe import BEAT_FILE

INTERVAL = 5.0


class Beat(bootsteps.StartStopStep):
    """Started once the worker is connected, stopped when it loses its connection.

    The event loop that receives the tasks runs the timer: when it is stuck, the file gets
    old.
    """

    requires = ("celery.worker.consumer.tasks:Tasks",)

    def __init__(self, parent: Any, **options: Any) -> None:
        super().__init__(parent, **options)
        self.file = Path(BEAT_FILE)
        self.timer: Any = None
        # The one of a previous container: /tmp stays when a container restarts.
        self.file.unlink(missing_ok=True)

    def start(self, parent: Any) -> None:
        self.file.touch()
        self.timer = parent.timer.call_repeatedly(INTERVAL, self.file.touch)

    def stop(self, parent: Any) -> None:
        if self.timer:
            self.timer.cancel()
            self.timer = None
        self.file.unlink(missing_ok=True)
