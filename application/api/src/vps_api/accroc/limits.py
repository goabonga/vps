# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What protects a public service: how often, how much, and how many at a time."""

import asyncio
import threading
import time
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from fastapi import HTTPException, Request

# A description that comes slower than that is given up.
UPLOAD_SECONDS = 60
# Descriptions that arrive at the same time: the memory of the api only holds one in full.
UPLOADS = 1
WAIT_SECONDS = 30


def problem(status: int, code: str, message: str) -> HTTPException:
    """An error with a sentence that the page shows as it is."""
    return HTTPException(status, {"code": code, "message": message})


BUSY = "Too many comparisons at the same time. Try again in a minute."


@dataclass(frozen=True)
class Rate:
    """At most count times in a number of seconds."""

    count: int
    seconds: int


class Limiter:
    """Counts by key in windows of time, in memory: no address is written anywhere.

    Each replica of the api counts alone.
    """

    MAX_KEYS = 10_000

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._counts: OrderedDict[tuple[str, str, int], int] = OrderedDict()
        self._lock = threading.Lock()

    def hit(self, name: str, key: str, rate: Rate) -> None:
        """Counts one more, and refuses it over the limit."""
        now = self._clock()
        window = int(now // rate.seconds)
        entry = (name, key, window)
        with self._lock:
            count = self._counts.get(entry, 0) + 1
            self._counts[entry] = count
            self._counts.move_to_end(entry)
            if len(self._counts) > self.MAX_KEYS:
                self._counts.popitem(last=False)
        if count > rate.count:
            error = problem(
                429, "too_many_requests", "Too many requests. Wait a little."
            )
            wait = int((window + 1) * rate.seconds - now) + 1
            error.headers = {"Retry-After": str(wait)}
            raise error


class Workshop:
    """Where the descriptions are read: a few in memory, one at work."""

    def __init__(self) -> None:
        self.uploads = asyncio.Semaphore(UPLOADS)
        self._work = threading.Lock()

    @contextmanager
    def working(self) -> Iterator[None]:
        """For the thread of a route. Taken before the database: waiting holds no connection."""
        if not self._work.acquire(timeout=WAIT_SECONDS):
            raise problem(503, "busy", BUSY)
        try:
            yield
        finally:
            self._work.release()


async def upload(request: Request) -> AsyncIterator[bytes]:
    """The body of a request, that holds a description until the answer is ready."""
    workshop: Workshop = request.app.state.workshop
    try:
        async with asyncio.timeout(WAIT_SECONDS):
            await workshop.uploads.acquire()
    except TimeoutError as error:
        raise problem(503, "busy", BUSY) from error
    try:
        try:
            async with asyncio.timeout(UPLOAD_SECONDS):
                body = await request.body()
        except TimeoutError as error:
            raise problem(408, "too_slow", "The upload took too long.") from error
        yield body
    finally:
        workshop.uploads.release()
