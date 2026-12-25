# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What a stranger may ask: how much at once, and how often."""

import time
from collections import OrderedDict
from ipaddress import IPv6Address, ip_address
from threading import Lock

from fastapi import HTTPException, Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class BodyLimit:
    """Refuses a body that is larger than what the routes need, before it is parsed."""

    def __init__(self, app: ASGIApp, size: int) -> None:
        self.app = app
        self.size = size

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        body = b""
        more = True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return None
            body += message.get("body", b"")
            more = message.get("more_body", False)
            if len(body) > self.size:
                detail = f"the request is larger than {self.size} bytes"
                refusal = JSONResponse({"detail": detail}, 413)
                return await refusal(scope, receive, send)

        given = False

        async def replay() -> Message:
            nonlocal given
            if given:
                return await receive()
            given = True
            return {"type": "http.request", "body": body, "more_body": False}

        return await self.app(scope, replay, send)


def client(request: Request) -> str:
    """The address of the client. An IPv6 one counts for its whole network.

    uvicorn reads it from X-Forwarded-For when a proxy of FORWARDED_ALLOW_IPS says it.
    """
    host = request.client.host if request.client else ""
    try:
        address = ip_address(host)
    except ValueError:
        return host
    if isinstance(address, IPv6Address):
        return str(int(address) >> 64)
    return host


class RateLimit:
    """At most count requests in seconds, for each client of this process.

    The addresses are only in memory, and only until their time is over. Use it as a
    dependency of a route.
    """

    CLIENTS = 10_000

    def __init__(self, count: int, seconds: float) -> None:
        self.count = count
        self.seconds = seconds
        # When the period of each client started, the oldest first, and its requests.
        self.periods: OrderedDict[str, tuple[float, int]] = OrderedDict()
        self.lock = Lock()

    def __call__(self, request: Request) -> None:
        now = time.monotonic()
        key = client(request)
        with self.lock:
            while self.periods:
                oldest, (started, _) = next(iter(self.periods.items()))
                full = len(self.periods) > self.CLIENTS
                if now - started < self.seconds and not full:
                    break
                del self.periods[oldest]
            started, seen = self.periods.get(key, (now, 0))
            self.periods[key] = (started, seen + 1)
        if seen >= self.count:
            wait = int(started + self.seconds - now) + 1
            raise HTTPException(
                429, "too many requests, try again later", {"Retry-After": str(wait)}
            )
