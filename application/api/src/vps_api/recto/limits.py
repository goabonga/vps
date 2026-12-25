# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What protects a public service: how often, and how much."""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from vps_api.recto.sandbox import MAX_FILE

MAX_REQUEST = 16 * 1024


def problem(status: int, code: str, message: str, line: int = 0) -> HTTPException:
    """An error that the page translates by its code. line is the one of the XML."""
    detail = {"code": code, "message": message}
    return HTTPException(status, {**detail, "line": line} if line else detail)


@dataclass(frozen=True)
class Rate:
    """At most count times in a number of seconds."""

    count: int
    seconds: int


class Limiter:
    """Counts in windows of time, in memory: no address is ever written.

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
        entry = (name, key, window)
        with self._lock:
            count = self._counts.pop(entry, 0) + 1
            if len(self._counts) >= self.MAX_KEYS:
                # The one that was not used for the longest time.
                self._counts.pop(next(iter(self._counts)))
            self._counts[entry] = count
        if count > rate.count:
            error = problem(
                429, "too_many_requests", "too many requests, wait a little"
            )
            wait = int((window + 1) * rate.seconds - now) + 1
            error.headers = {"Retry-After": str(wait)}
            raise error


class BodyLimit:
    """Refuses a request that is too large, before it fills the memory."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        is_file = scope["path"] in ("/api/recto/check", "/api/recto/log/checks")
        limit = MAX_FILE if is_file else MAX_REQUEST
        size = 0

        async def limited() -> Message:
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > limit:
                raise problem(413, "too_large", f"more than {limit} bytes were sent")
            return message

        await self.app(scope, limited, send)
