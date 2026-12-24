# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Sends the tasks of sillage to the queue, at regular times.

The api does not know Redis: it writes in the database that a version waits for its check,
and the worker looks for them. The timer of the worker is enough for that, where the
scheduler of Celery would be one more process, with its memory. Several workers may send
the same task: the second one finds nothing to do.
"""

import logging
from typing import Any

from celery import bootsteps

CHECK_PENDING = "vps-run.sillage.check-pending"
CHECK_ALL = "vps-run.sillage.check-all"
SECONDS = {CHECK_PENDING: 5.0, CHECK_ALL: 3600.0}


def is_worth_a_line(record: logging.LogRecord) -> bool:
    """Celery writes two lines for each task: the ones that come every 5 seconds are not
    kept, unless something goes wrong."""
    name = record.args.get("name") if isinstance(record.args, dict) else None
    return name != CHECK_PENDING or record.levelno > logging.INFO


class Schedule(bootsteps.StartStopStep):
    """Started once the worker is connected, stopped when it loses its connection."""

    requires = ("celery.worker.consumer.tasks:Tasks",)

    def __init__(self, parent: Any, **options: Any) -> None:
        super().__init__(parent, **options)
        self.timers: list[Any] = []
        for name in ("celery.worker.strategy", "celery.app.trace"):
            logging.getLogger(name).addFilter(is_worth_a_line)

    def start(self, parent: Any) -> None:
        for name, seconds in SECONDS.items():
            self.send(parent.app, name, seconds)
            self.timers.append(
                parent.timer.call_repeatedly(
                    seconds, self.send, (parent.app, name, seconds)
                )
            )

    @staticmethod
    def send(app: Any, name: str, seconds: float) -> None:
        # A task still in the queue when the next one arrives is dropped.
        app.send_task(name, expires=seconds, retry=False, ignore_result=True)

    def stop(self, parent: Any) -> None:
        for timer in self.timers:
            timer.cancel()
        self.timers.clear()
