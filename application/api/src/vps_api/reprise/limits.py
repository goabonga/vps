# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What protects a public service: how often, and how much."""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import HTTPException, Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_BODY = 16 * 1024


def problem(status: int, code: str, message: str) -> HTTPException:
    """An error that the page translates by its code."""
    return HTTPException(status, {"code": code, "message": message})


@dataclass(frozen=True)
class Rate:
    """At most count times in a number of seconds."""

    count: int
    seconds: int


class Limiter:
    """Counts by key in windows of time, in the memory of this api: nothing is written."""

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
            last, count = self._counts.pop((name, key), (window, 0))
            count = count + 1 if last == window else 1
            if len(self._counts) >= self.MAX_KEYS:
                # The one that was not used for the longest time.
                self._counts.pop(next(iter(self._counts)))
            self._counts[name, key] = (window, count)
        if count > rate.count:
            error = problem(
                429, "too_many_requests", "too many requests, wait a little"
            )
            wait = int((window + 1) * rate.seconds - now) + 1
            error.headers = {"Retry-After": str(wait)}
            raise error


async def body_of(request: Request, limit: int) -> bytes:
    """Reads a body, and stops as soon as it is too large."""
    chunks = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise problem(413, "too_large", f"more than {limit} bytes were sent")
        chunks.append(chunk)
    return b"".join(chunks)


class BodyLimit:
    """Refuses a large body before the framework reads it. The reports have their own limit."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].rstrip("/").endswith("/reports"):
            return await self.app(scope, receive, send)
        size = 0

        async def limited() -> Message:
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_BODY:
                raise problem(413, "too_large", f"more than {MAX_BODY} bytes were sent")
            return message

        await self.app(scope, limited, send)
