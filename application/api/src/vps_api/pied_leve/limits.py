# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What protects a public service: how often, how much, and how many at once."""

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from fastapi import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_REQUEST = 64 * 1024
MAX_WHOLE_PLAN = 400 * 1024
WHOLE_PLANS = {"/api/pied-leve/events", "/api/pied-leve/event/changes"}


def problem(status: int, code: str, message: str, **more: object) -> HTTPException:
    """An error that the interface explains by its code."""
    return HTTPException(status, {"code": code, "message": message, **more})


@dataclass(frozen=True)
class Rate:
    """At most count times in a number of seconds."""

    count: int
    seconds: int


class Limiter:
    """Counts by key in windows of time, in memory: addresses are never written.

    Each replica of the api counts alone.
    """

    MAX_KEYS = 10_000

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._counts: dict[tuple[str, str, int], int] = {}
        self._lock = threading.Lock()

    def hit(self, name: str, key: str, rate: Rate) -> None:
        """Counts one more, and refuses it over the limit."""
        now = self._clock()
        window = int(now // rate.seconds)
        entry = name, key, window
        with self._lock:
            count = self._counts.pop(entry, 0) + 1
            if len(self._counts) >= self.MAX_KEYS:
                # The one that was not used for the longest time.
                self._counts.pop(next(iter(self._counts)))
            self._counts[entry] = count
        if count > rate.count:
            error = problem(429, "too_many", "too many requests, wait a little")
            wait = int((window + 1) * rate.seconds - now) + 1
            error.headers = {"Retry-After": str(wait)}
            raise error


class OneAtATime:
    """The solver takes a whole processor: a second request waits, then gives up."""

    def __init__(self, patience: float = 20) -> None:
        self._lock = threading.Lock()
        self._patience = patience

    @contextmanager
    def turn(self) -> Iterator[None]:
        if not self._lock.acquire(timeout=self._patience):
            error = problem(503, "busy", "other plans are being computed, try again")
            error.headers = {"Retry-After": "10"}
            raise error
        try:
            yield
        finally:
            self._lock.release()


class BodyLimit:
    """Refuses a request that is too large, before it fills the memory."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = MAX_WHOLE_PLAN if scope["path"] in WHOLE_PLANS else MAX_REQUEST
        size = 0

        async def limited() -> Message:
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > limit:
                raise problem(413, "too_large", f"more than {limit} bytes were sent")
            return message

        await self.app(scope, limited, send)
