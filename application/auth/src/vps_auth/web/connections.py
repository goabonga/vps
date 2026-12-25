# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""How long a connection may take, how many there may be, and what a request looks like.

uvicorn reads HTTP. It bounds the time of a kept connection, not the one of a request that
never ends. What is added is only made of the methods of asyncio.Protocol, and of the state of
h11: each connection has one deadline at any time, whatever it does.
"""

import asyncio
import json
import time
from collections import Counter
from collections.abc import Callable
from typing import Any

import h11
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send
from uvicorn import Config
from uvicorn.protocols.http.h11_impl import H11Protocol, RequestResponseCycle

from vps_auth.service import EVENTS, logger
from vps_auth.web.context import UNKNOWN

# Seconds, from the first byte of a request (or the connection) to its last one. A body has
# less, in context.body: who sends it slowly gets an answer.
REQUEST_LASTS = 15.0
# From the last byte of a request to the last one of its answer: longer than what waits for a
# password or for PostgreSQL.
ANSWER_LASTS = 60.0
# Between two requests.
IDLE_LASTS = 5
# The address, the names and the values. A cookie of ours has a few hundred bytes.
LONGEST_HEAD = 32 * 1024
# At the same time, on one port.
MOST_PUBLIC, MOST_INTERNAL = 400, 100
# Of them, for one address, when it is known.
MOST_FOR_ONE = 40
# Requests in a second for one address, behind a proxy, and how many may come together. One
# process answers about 700 simple requests in a second: a single caller does not take them all,
# and the ones that are over wait for their turn.
RATE, TOGETHER = 50.0, 200


class Limits(Config):
    """The settings of uvicorn, with the number of connections."""

    def __init__(self, app: ASGIApp, most: int, one: int | None, **more: Any) -> None:
        self.most, self.one = most, one
        super().__init__(
            app,
            http=Connection,
            ws="none",
            timeout_keep_alive=IDLE_LASTS,
            h11_max_incomplete_event_size=LONGEST_HEAD,
            **more,
        )


class Connection(H11Protocol):
    config: Limits
    # What waits for the other side can be closed for somebody else: nothing is lost but time.
    waiting = True
    closed = False
    # Whether the deadline is the one of a request whose head did not come whole.
    begun = False
    known: RequestResponseCycle | None = None
    since = 0.0
    limit: asyncio.TimerHandle | None = None

    def connection_made(self, transport: asyncio.Transport) -> None:  # type: ignore[override]
        super().connection_made(transport)
        self.begin()
        others = [
            item
            for item in self.connections
            if isinstance(item, Connection) and item is not self and not item.closed
        ]
        if self.config.one is not None and self.client:
            mine = [
                item
                for item in others
                if item.client and item.client[0] == self.client[0]
            ]
            self.make_room(mine, self.config.one)
        if not self.closed:
            self.make_room(
                [item for item in others if not item.closed], self.config.most
            )

    def make_room(self, others: list["Connection"], most: int) -> None:
        """The one that waits for the longest time leaves.

        Closing the last one that came would let slow ones keep everybody out: a real request
        only waits for some milliseconds.
        """
        if len(others) < most:
            return
        slow = [item for item in others if item.waiting]
        min(slow, key=lambda item: item.since, default=self).drop()

    def drop(self) -> None:
        self.closed = True
        self.stop_waiting()
        self.transport.abort()

    def stop_waiting(self) -> None:
        if self.limit:
            self.limit.cancel()
            self.limit = None

    def wait(self, seconds: float) -> None:
        self.stop_waiting()
        self.limit = self.loop.call_later(seconds, self.drop)

    def begin(self) -> None:
        self.begun = self.waiting = True
        self.since = self.loop.time()
        self.wait(REQUEST_LASTS)

    def data_received(self, data: bytes) -> None:
        if self.closed:
            return
        if self.conn.their_state is h11.IDLE and not self.begun:
            self.begin()
        super().data_received(data)
        self.follow()

    def on_response_complete(self) -> None:
        super().on_response_complete()
        self.follow()

    def follow(self) -> None:
        """What changed. A deadline is only replaced when something was finished."""
        answering = self.cycle is not None and not self.cycle.response_complete
        if not answering:
            # The previous deadline stays: the answer may not have left yet, nor the end of a
            # body that nobody read have come.
            if not self.waiting:
                self.waiting, self.since = True, self.loop.time()
            return
        if self.cycle is not self.known:
            if not self.begun:
                # It came with the previous one.
                self.begin()
            self.known, self.begun = self.cycle, False
        if self.waiting and self.conn.their_state not in {h11.IDLE, h11.SEND_BODY}:
            self.waiting = False
            self.wait(ANSWER_LASTS)

    def connection_lost(self, exc: Exception | None) -> None:
        self.closed = True
        self.stop_waiting()
        super().connection_lost(exc)


class Gate:
    """What is refused by the head of a request, whatever its path, before it is read."""

    def __init__(
        self, app: ASGIApp, address: Callable[[Request], str] | None = None
    ) -> None:
        self.app, self.address = app, address
        self.counts: Counter[str] = Counter()
        # When each address has used nothing any more. The ones of the past say nothing.
        self.used_until: dict[str, float] = {}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if refused := check_head(scope):
            await refuse(refused, scope, receive, send)
            return
        if self.address is None:
            await self.app(scope, receive, send)
            return
        # Every connection comes from the proxy: only the head says for whom.
        address = self.address(Request(scope))
        if address == UNKNOWN:
            # Whoever is in front must write it: without it, everybody would count for one, or
            # each caller would choose its own.
            logger.error(json.dumps({"event": "no-address"}))
            EVENTS.labels("no-address").inc()
            await refuse(400, scope, receive, send)
            return
        if self.counts[address] >= MOST_FOR_ONE:
            await refuse(429, scope, receive, send)
            return
        self.counts[address] += 1
        try:
            if wait := self.turn(address):
                await asyncio.sleep(wait)
            await self.app(scope, receive, send)
        finally:
            self.counts[address] -= 1
            if not self.counts[address]:
                del self.counts[address]

    def turn(self, address: str) -> float:
        """How long this request waits for its turn, in seconds: under a second, since few of
        one address wait together. Refused at once, a caller would only ask again faster."""
        now = time.monotonic()
        until = max(self.used_until.get(address, 0), now) + 1 / RATE
        self.used_until[address] = until
        if len(self.used_until) > 5000:
            kept = {name: at for name, at in self.used_until.items() if at > now}
            self.used_until = kept
        return max(0, until - now - TOGETHER / RATE)


def check_head(scope: Scope) -> int | None:
    names = [name for name, _ in scope["headers"]]
    if b"transfer-encoding" in names and (
        b"content-length" in names or scope["http_version"] == "1.0"
    ):
        # RFC 9112, 6.1: a proxy may see another end of the request than we do.
        return 400
    size = len(scope.get("raw_path") or b"") + len(scope["query_string"])
    size += sum(len(name) + len(value) for name, value in scope["headers"])
    return 431 if size > LONGEST_HEAD else None


async def refuse(status: int, scope: Scope, receive: Receive, send: Send) -> None:
    """The connection ends with it: what follows on it is not read as a request."""
    headers = {"Connection": "close", "Cache-Control": "no-store"}
    text = "The request is refused."
    await PlainTextResponse(text, status, headers)(scope, receive, send)
