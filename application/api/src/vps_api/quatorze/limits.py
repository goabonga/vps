# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What one visitor may ask, so that nobody fills the server.

The counters are in the memory of the process: the api has one replica. With more, each one
has its own, and the limits are that much higher.
"""

import time
from collections.abc import Callable
from ipaddress import IPv6Address, ip_address

from starlette.types import ASGIApp, Receive, Scope, Send

from vps_api.quatorze.errors import Refused

MAX_BODY = 64 * 1024
MINUTE = 60
HOUR = 3600


class Limiter:
    """At most `most` calls by key in a window of `seconds`."""

    def __init__(
        self, most: int, seconds: int, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.most = most
        self.seconds = seconds
        self.clock = clock
        self.window = -1
        self.counts: dict[str, int] = {}

    def take(self, key: str) -> None:
        """Counts a call. Raises Refused when there were too many."""
        now = self.clock()
        window = int(now // self.seconds)
        if window != self.window:
            # Every counter goes at once: they never outlive their window.
            self.window, self.counts = window, {}
        count = self.counts.get(key, 0) + 1
        self.counts[key] = count
        if count > self.most:
            wait = int((window + 1) * self.seconds - now) + 1
            raise Refused(429, "too_many", seconds=wait)


class Limits:
    """The limiters of an application."""

    def __init__(self) -> None:
        self.calls = Limiter(240, MINUTE)
        self.creations = Limiter(10, HOUR)
        self.all_creations = Limiter(200, HOUR)


def visitor(host: str | None) -> str:
    """The network of a visitor: whoever has an IPv6 address has 2**64 of them."""
    try:
        address = ip_address(host or "")
    except ValueError:
        return "unknown"
    if isinstance(address, IPv6Address):
        return str(address.ipv4_mapped or int(address) >> 64)
    return str(address)


class BodyLimit:
    """Refuses the bodies that are too long, or that do not say how long they are."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        headers = dict(scope["headers"]) if scope["type"] == "http" else {}
        length = headers.get(b"content-length", b"0")
        status = 0
        if b"transfer-encoding" in headers:
            status = 411
        elif not length.isdigit() or int(length) > MAX_BODY:
            status = 413
        if not status:
            return await self.app(scope, receive, send)
        body = b'{"detail":{"code":"too_long"}}'
        start = {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
                (b"connection", b"close"),
            ],
        }
        await send(start)
        await send({"type": "http.response.body", "body": body})
