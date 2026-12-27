# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The emails that wait to be sent, in threads of their own.

A server of emails that is slow delays the emails, and no page: the place of a request in its
line is free once the answer has left.
"""

import threading
import time
from collections import deque
from collections.abc import Callable

THREADS = 4
# Together, and the ones that a stranger can ask for: they do not take the place of the ones
# that tell somebody what happened to their account.
MOST, MOST_ASKED = 1000, 500
# Seconds, for the ones that are left when the service stops.
STOPS_IN = 8.0

type Job = Callable[[], None]


class Outbox:
    """Until it starts, each email is sent at once: a command has nothing else to do."""

    def __init__(self, lost: Callable[[str], None]) -> None:
        """lost is told why an email does not leave."""
        self.lost = lost
        self.told: deque[Job] = deque()
        self.asked: deque[Job] = deque()
        self.changed = threading.Condition()
        self.threads: list[threading.Thread] = []
        self.stopping = False

    def __len__(self) -> int:
        return len(self.told) + len(self.asked)

    def put(self, job: Job, asked: bool = False) -> None:
        """asked: somebody who proved nothing asked for it. It leaves after the others."""
        if not self.threads:
            job()
            return
        with self.changed:
            if len(self) < MOST and not (asked and len(self.asked) >= MOST_ASKED):
                (self.asked if asked else self.told).append(job)
                self.changed.notify()
                return
        self.lost("Full")

    def start(self) -> None:
        self.threads = [
            threading.Thread(target=self.run, name=f"emails-{number}", daemon=True)
            for number in range(THREADS)
        ]
        for thread in self.threads:
            thread.start()

    def next(self) -> Job | None:
        with self.changed:
            self.changed.wait_for(lambda: len(self) or self.stopping)
            waiting = self.told or self.asked
            return waiting.popleft() if waiting else None

    def run(self) -> None:
        while job := self.next():
            try:
                job()
            except Exception as error:
                # The database did not answer, for the text of an email.
                self.lost(type(error).__name__)

    def stop(self) -> None:
        """What still waits is sent, for as long as the others wait for us."""
        with self.changed:
            self.stopping = True
            self.changed.notify_all()
        until = time.monotonic() + STOPS_IN
        for thread in self.threads:
            thread.join(max(0, until - time.monotonic()))
        for _ in range(len(self)):
            self.lost("Stopped")
