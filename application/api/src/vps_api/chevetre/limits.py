# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What protects a public service: how much a request holds, and how often it comes."""

import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import HTTPException, Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from vps_api.chevetre.package import MAX_BYTES

MAX_REQUEST = 32 * 1024
# The largest events of Stripe are far below.
MAX_EVENT = 512 * 1024
# The names and the manifest come on top of the files.
MAX_PACKAGE = 2 * MAX_BYTES
LIMITS = {
    "/api/chevetre/stripe": MAX_EVENT,
    "/api/chevetre/packages": MAX_PACKAGE,
}
# The texts, then the pictures, of the inference.
PATTERNS = (
    (re.compile("/api/(v1|inference/try)/(embeddings|rerank)"), 1024 * 1024),
    # The pictures come in the text of these ones.
    (
        re.compile("/api/(v1|inference/try)/(chat/completions|pipelines)"),
        8 * 1024 * 1024,
    ),
    (
        re.compile(r"/api/(v1|inference/try)/(images|jobs/[^/]+/pictures)/[^/]+"),
        15 * 1024 * 1024 + 4096,
    ),
    (re.compile("/api/(v1|inference/try)/audio/transcriptions"), 20 * 1024 * 1024),
)
# What the large requests of a process may hold together. Its memory is small.
MAX_HELD = 80 * 1024 * 1024


def limit_of(path: str) -> int:
    for pattern, limit in PATTERNS:
        if pattern.fullmatch(path):
            return limit
    return LIMITS.get(path, MAX_REQUEST)


def problem(status: int, code: str, message: str) -> HTTPException:
    """An error that the page translates by its code."""
    return HTTPException(status, {"code": code, "message": message})


@dataclass(frozen=True)
class Rate:
    count: int
    seconds: int


class Limiter:
    """Counts in windows of time, in memory: the addresses are written nowhere.

    Each replica of the api counts alone. What must hold for all of them is counted in the
    database: see accounts.ask.
    """

    MAX_KEYS = 10_000

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.counts: OrderedDict[tuple[str, str, int], int] = OrderedDict()
        self.lock = threading.Lock()

    def hit(self, name: str, request: Request, rate: Rate) -> None:
        """Counts one more for the address of the client, and refuses it over the limit."""
        # Behind the gateway, uvicorn reads it in X-Forwarded-For.
        address = request.client.host if request.client else ""
        now = self.clock()
        window = int(now // rate.seconds)
        key = (name, address, window)
        with self.lock:
            count = self.counts.pop(key, 0) + 1
            self.counts[key] = count
            if len(self.counts) > self.MAX_KEYS:
                self.counts.popitem(last=False)
        if count > rate.count:
            error = problem(429, "too-many", "too many requests, wait a little")
            wait = int((window + 1) * rate.seconds - now) + 1
            error.headers = {"Retry-After": str(wait)}
            raise error


class BodyLimit:
    """Refuses a request that is too large, before it fills the memory."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.held = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = limit_of(scope["path"])
        size = 0

        async def limited() -> Message:
            nonlocal size
            message = await receive()
            came = len(message.get("body", b""))
            size += came
            self.held += came
            if size > limit:
                raise problem(413, "too-large", f"more than {limit} bytes were sent")
            if size > MAX_REQUEST and self.held > MAX_HELD:
                raise problem(503, "busy", "too many large requests at once")
            return message

        try:
            await self.app(scope, limited, send)
        finally:
            self.held -= size
