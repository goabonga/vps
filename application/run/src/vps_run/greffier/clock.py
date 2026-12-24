# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Asks for a round from time to time, while the worker listens to its queue.

The task itself knows whether a round is due, so asking too often costs one request to the
database, and several workers do not read more than one. This spares the memory of a scheduler
in a process of its own.
"""

from typing import Any

from celery import bootsteps

INTERVAL = 300.0
FIRST = 5.0
READ = "greffier.read"


class Clock(bootsteps.StartStopStep):
    """Started once the worker is connected, stopped when it loses its connection."""

    requires = ("celery.worker.consumer.tasks:Tasks",)

    def __init__(self, parent: Any, **options: Any) -> None:
        super().__init__(parent, **options)
        self.timers: list[Any] = []

    def start(self, parent: Any) -> None:
        def ask() -> None:
            # A worker that is late does not find several requests.
            parent.app.send_task(READ, expires=INTERVAL, ignore_result=True)

        self.timers = [
            parent.timer.call_after(FIRST, ask),
            parent.timer.call_repeatedly(INTERVAL, ask),
        ]

    def stop(self, parent: Any) -> None:
        for timer in self.timers:
            timer.cancel()
        self.timers = []
