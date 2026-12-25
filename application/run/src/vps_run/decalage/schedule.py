# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Sends the task of décalage to the queue, four times a day.

The timer of the worker is enough: the scheduler of Celery would be one more process, with its
memory. Several workers may send the same task: it writes the same days again.
"""

from typing import Any

from celery import bootsteps

REFRESH = "vps-run.decalage.refresh"
SECONDS = 6 * 3600.0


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
        app.send_task(REFRESH, expires=SECONDS, retry=False, ignore_result=True)

    def stop(self, parent: Any) -> None:
        if self.timer:
            self.timer.cancel()
            self.timer = None
