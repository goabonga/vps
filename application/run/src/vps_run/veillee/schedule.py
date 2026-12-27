# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Asks for a reading of the BOAMP every hour. The reading itself says whether it is due.

The timer of the worker is enough: the scheduler of Celery would be one more process, with its
memory. Several workers may ask at the same time: only one reads.
"""

from typing import Any

from celery import bootsteps

UPDATE = "vps-run.veillee.update"
SECONDS = 3600.0


class Schedule(bootsteps.StartStopStep):
    """Started once the worker is connected, stopped when it loses its connection."""

    requires = ("celery.worker.consumer.tasks:Tasks",)

    def __init__(self, parent: Any, **options: Any) -> None:
        super().__init__(parent, **options)
        self.timer: Any = None

    def start(self, parent: Any) -> None:
        self.send(parent.app)
        self.timer = parent.timer.call_repeatedly(SECONDS, self.send, (parent.app,))

    @staticmethod
    def send(app: Any) -> None:
        # A task still in the queue when the next one arrives is dropped.
        app.send_task(UPDATE, expires=SECONDS, retry=False, ignore_result=True)

    def stop(self, parent: Any) -> None:
        if self.timer:
            self.timer.cancel()
            self.timer = None
