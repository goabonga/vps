# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What a service open to everybody accepts: how much, and how often."""

import asyncio
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import HTTPException, Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_REQUEST = 64 * 1024
# The large bodies wait for each other, so that they never fill the 256 MB of the container
# together. One that takes longer than this to arrive is given up.
LARGE_AT_ONCE = 1
LARGE_SECONDS = 60


def problem(status: int, code: str, message: str) -> HTTPException:
    """An error that the page translates by its code."""
    return HTTPException(status, {"code": code, "message": message})


@dataclass(frozen=True)
class Rate:
    """At most count times in a number of seconds."""

    count: int
    seconds: int


class Limiter:
    """Counts by key in windows of time, in memory: each replica of the api counts alone."""

    MAX_KEYS = 10_000

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._counts: dict[tuple[str, str], tuple[int, int]] = {}
        self._lock = threading.Lock()

    def hit(self, name: str, key: str, rate: Rate) -> None:
        """Counts one more, and refuses it over the limit."""
        now = self._clock()
        window = int(now // rate.seconds)
        with self._lock:
            before, count = self._counts.pop((name, key), (window, 0))
            count = count + 1 if before == window else 1
            if len(self._counts) >= self.MAX_KEYS:
                # The one that was not used for the longest time.
                self._counts.pop(next(iter(self._counts)))
            self._counts[name, key] = (window, count)
        if count > rate.count:
            error = problem(429, "too_many_requests", "too many requests, wait")
            error.headers = {
                "Retry-After": str(int((window + 1) * rate.seconds - now) + 1)
            }
            raise error


def hit(request: Request, name: str, key: str, rate: Rate) -> None:
    limiter: Limiter = request.app.state.limiter
    limiter.hit(name, key, rate)


class BodyLimit:
    """Refuses a body that is too large before it fills the memory."""

    def __init__(self, app: ASGIApp, larger: dict[str, int] | None = None) -> None:
        """larger: the paths that take more than MAX_REQUEST bytes, and how many."""
        self.app = app
        self.larger = larger or {}
        self.slots = asyncio.Semaphore(LARGE_AT_ONCE)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        large = self.larger.get(scope["path"])
        if large is None:
            return await self._limited(MAX_REQUEST, scope, receive, send)
        async with self.slots:
            await self._limited(large, scope, receive, send)

    async def _limited(
        self, limit: int, scope: Scope, receive: Receive, send: Send
    ) -> None:
        size, complete = 0, False
        deadline = asyncio.get_running_loop().time() + LARGE_SECONDS

        async def limited() -> Message:
            nonlocal size, complete
            if complete:
                # What comes after the body tells that the client left.
                return await receive()
            try:
                async with asyncio.timeout_at(deadline):
                    message = await receive()
            except TimeoutError as error:
                raise problem(408, "too_slow", "the body takes too long") from error
            size += len(message.get("body", b""))
            complete = not message.get("more_body", False)
            if size > limit:
                raise problem(413, "too_large", f"more than {limit} bytes were sent")
            return message

        await self.app(scope, limited, send)
