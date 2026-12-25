# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What protects the routes: the secrets, how often, and how much."""

import hashlib
import re
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_BODY = 32 * 1024

# So that the tools that look for leaked secrets, and people, know what they see.
PREFIX = "decalage_"
_SECRET = re.compile(PREFIX + r"[A-Za-z0-9_-]{43}")


def new_secret() -> str:
    """256 random bits: nobody can guess it, and its hash needs no salt."""
    return PREFIX + secrets.token_urlsafe(32)


def hash_of(secret: str) -> bytes:
    return hashlib.sha256(secret.encode()).digest()


def bearer(header: str | None) -> bytes | None:
    """The hash of the secret of an Authorization header, when it can be one of ours."""
    scheme, _, secret = (header or "").partition(" ")
    if scheme.lower() != "bearer" or not _SECRET.fullmatch(secret):
        return None
    return hash_of(secret)


class Limiter:
    """At most count times in a number of seconds, for all the visitors together.

    The api only sees the address of the gateway, so it cannot tell them apart, and it writes
    no address. Each replica counts alone.
    """

    def __init__(
        self, count: int, seconds: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._times: deque[float] = deque(maxlen=count)
        self._seconds = seconds
        self._clock = clock
        self._lock = threading.Lock()

    def hit(self) -> None:
        now = self._clock()
        with self._lock:
            full = len(self._times) == self._times.maxlen
            wait = self._times[0] + self._seconds - now if full else 0
            if wait <= 0:
                self._times.append(now)
                return
        headers = {"Retry-After": str(int(wait) + 1)}
        raise HTTPException(429, "too many requests, wait a little", headers)


class BodyLimit:
    """Refuses a request that is too large, before it fills the memory."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        size = 0

        async def limited() -> Message:
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_BODY:
                raise HTTPException(413, f"more than {MAX_BODY} bytes were sent")
            return message

        await self.app(scope, limited if scope["type"] == "http" else receive, send)
