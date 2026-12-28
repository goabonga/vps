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
from contextlib import AbstractAsyncContextManager
from typing import Any

import h11
from fastapi import HTTPException
from prometheus_client import Gauge
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from uvicorn import Config
from uvicorn.protocols.http.h11_impl import H11Protocol, RequestResponseCycle

from vps_auth.service import EVENTS, logger, network_of
from vps_auth.watch import CROWD
from vps_auth.web.challenge import for_person
from vps_auth.web.context import HEADERS, KEPT, UNKNOWN, Context, body, context
from vps_auth.web.lines import Full, Line

# Seconds, from the first byte of a request (or the connection) to its last one. A body has
# less, in context.body: who sends it slowly gets an answer.
REQUEST_LASTS = 15.0
# From the last byte of a request to the last one of its answer: longer than what waits for a
# password or for PostgreSQL.
ANSWER_LASTS = 30.0
# Between two requests.
IDLE_LASTS = 5
# The address, the names and the values. A cookie of ours has a few hundred bytes.
LONGEST_HEAD = 32 * 1024
# At the same time, on one port.
MOST_PUBLIC, MOST_INTERNAL = 700, 100
# Of them, for one address, when it is known.
MOST_FOR_ONE = 40
# How many requests of one address may come together, behind a proxy, before the ones of a
# second are counted. One process answers about 700 simple requests in a second: a single caller
# does not take them all, and the ones that are over wait for their turn.
TOGETHER = 200
# How many wait for that turn. The others are refused: they would fill the port.
MOST_LATE = 40
# The places, then how many wait for one. Together they fill neither the port, nor the 40
# threads, nor what the proxy in front lets wait for one service: for Envoy, 1024 requests.
PAGES, PROGRAMS, KNOWN, LIGHT = (16, 180), (4, 80), (6, 60), (10, 80)
# In a line, for one address, and for one /48 of IPv6. The pages of a person are asked for one
# after the other; the server of an application calls for everybody.
PAGES_FOR_ONE, PROGRAMS_FOR_ONE, LIGHT_FOR_ONE, WIDER = 8, 20, 20, 4
# For one account that proves itself, and for one application.
KNOWN_FOR_ACCOUNT, KNOWN_FOR_CLIENT = 4, 40
# Bodies that are on their way, and for one caller. A real one comes with its head.
MOST_SENDING, SENDING_FOR_ONE = 80, 8
# What programs call. The answer to an error of theirs is in JSON.
FOR_PROGRAMS = {"/token", "/revoke", "/userinfo", "/device_authorization"}
# What the server of an application calls for somebody, who is the one that waits.
FOR_PEOPLE = {
    *("/authorize-challenge", "/authorize-challenge/sign-up"),
    "/authorize-challenge/link",
}
# Seconds, said to who is refused.
AGAIN = 2


WAITING = Gauge("vps_auth_waiting", "Requests that wait for a place", ["line"])
FREE = Gauge("vps_auth_free_places", "Places that nobody has", ["line"])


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
        if self.config.one is None and len(self.connections) <= self.config.most:
            return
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
        self, app: ASGIApp, limited: bool = False, measured: bool = True
    ) -> None:
        """limited: behind the proxy that says who calls.

        measured: the lines of this port are the ones of the metrics.
        """
        self.app, self.limited = app, limited
        self.counts: Counter[str] = Counter()
        self.networks: Counter[str] = Counter()
        self.late = 0
        self.pages, self.programs = Line(*PAGES), Line(*PROGRAMS)
        self.known, self.light = Line(*KNOWN), Line(*LIGHT)
        self.sending: dict[object, tuple[str, asyncio.Timeout]] = {}
        if limited and measured:
            measure("pages", self.pages)
            measure("programs", self.programs)
            measure("known", self.known)
            measure("light", self.light)
        # When each address has used nothing any more. The ones of the past say nothing.
        self.used_until: dict[str, float] = {}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if refused := check_head(scope):
            await refuse(refused, scope, receive, send)
            return
        if not self.limited:
            await self.app(scope, receive, send)
            return
        # Every connection comes from the proxy: only the head says for whom.
        ctx = context(Request(scope))
        address, limits = ctx.address, ctx.service.settings.limits
        if address == UNKNOWN:
            # Whoever is in front must write it: without it, everybody would count for one, or
            # each caller would choose its own.
            logger.error(json.dumps({"event": "no-address"}))
            EVENTS.labels("no-address").inc()
            await refuse(400, scope, receive, send)
            return
        wide = network_of(address)
        if (
            self.counts[address] >= MOST_FOR_ONE
            or self.networks[wide] >= MOST_FOR_ONE * WIDER
        ):
            await refuse(429, scope, receive, send)
            return
        self.counts[address] += 1
        self.networks[wide] += 1
        try:
            await self.wait("all", address, limits.requests_a_second)
            await self.answer(ctx, scope, receive, send)
        except Full as full:
            # Before the database and the passwords: it costs little.
            EVENTS.labels("too-many-at-once" if full.own else "crowded").inc()
            if not full.own:
                ctx.service.saw(CROWD)
            await refuse(429 if full.own else 503, scope, receive, send)
        finally:
            for counts, name in (self.counts, address), (self.networks, wide):
                counts[name] -= 1
                if not counts[name]:
                    del counts[name]

    async def sleep(self, seconds: float) -> None:
        if self.late >= MOST_LATE:
            raise Full(own=True)
        self.late += 1
        try:
            await asyncio.sleep(seconds)
        finally:
            self.late -= 1

    async def answer(
        self, ctx: Context, scope: Scope, receive: Receive, send: Send
    ) -> None:
        content = b""
        if scope["method"] not in {"GET", "HEAD"}:
            # Before the place: who sends it slowly keeps none.
            try:
                caller = network_of(ctx.address)
                content = await self.read(caller, Request(scope, receive))
            except HTTPException as error:
                await refuse(error.status_code, scope, receive, send)
                return
            receive = again(content, receive)
        if scope["path"] in FOR_PEOPLE:
            ctx = for_person(ctx, content)
        place = self.place(ctx, scope, content)
        if KEPT not in scope and not is_quick(scope["path"]):
            rate = ctx.service.settings.limits.pages_a_second
            await self.wait("pages", ctx.address, rate)
        async with place:
            await self.app(scope, receive, send)

    async def read(self, caller: str, request: Request) -> bytes:
        """The body. When too many are on their way, the oldest one of the caller that has the
        most ends: the slow ones keep nobody out."""
        counts = Counter(name for name, _ in self.sending.values())
        if counts[caller] >= SENDING_FOR_ONE:
            raise Full(own=True)
        if len(self.sending) >= MOST_SENDING:
            most = max(counts.values())
            oldest = next(k for k, v in self.sending.items() if counts[v[0]] == most)
            self.sending.pop(oldest)[1].reschedule(0)
        key = object()
        try:
            async with asyncio.timeout(None) as limit:
                self.sending[key] = (caller, limit)
                return await body(request)
        except TimeoutError as error:
            raise Full(own=False) from error
        finally:
            self.sending.pop(key, None)

    def place(
        self, ctx: Context, scope: Scope, content: bytes
    ) -> AbstractAsyncContextManager[None]:
        """In the line of who proves that they are known here, or in the one of everybody."""
        address, path = ctx.address, scope["path"]
        name: str | None
        if is_light(path) and scope["method"] in {"GET", "HEAD"}:
            # Neither the database nor a secret: it does not wait behind the others.
            line, one, name, most = self.light, LIGHT_FOR_ONE, None, 0
        elif path in FOR_PROGRAMS or (path in FOR_PEOPLE and not ctx.person):
            line, one = self.programs, PROGRAMS_FOR_ONE
            name, most = ctx.calling(content), KNOWN_FOR_CLIENT
        else:
            line, one = self.pages, PAGES_FOR_ONE
            name, most = ctx.place, KNOWN_FOR_ACCOUNT
        if name and self.known.counts[name] < most:
            scope[KEPT] = True
            return self.known.place((name, most))
        if (wide := network_of(address)) == address:
            return line.place((address, one))
        return line.place((address, one), (wide, one * WIDER))

    async def wait(self, name: str, address: str, rate: float) -> None:
        """Until the turn of this address, and of its network."""
        wait = self.turn(f"{name} {address}", rate)
        if (wide := network_of(address)) != address:
            wait = max(wait, self.turn(f"{name} {wide}", rate * WIDER))
        if wait:
            await self.sleep(wait)

    def turn(self, name: str, rate: float) -> float:
        """How long this request waits for its turn, in seconds. Refused at once, a caller
        would only ask again faster."""
        now = time.monotonic()
        until = max(self.used_until.get(name, 0), now) + 1 / rate
        self.used_until[name] = until
        if len(self.used_until) > 5000:
            kept = {name: at for name, at in self.used_until.items() if at > now}
            self.used_until = kept
        return max(0, until - now - TOGETHER / rate)


def measure(name: str, line: Line) -> None:
    WAITING.labels(name).set_function(lambda: line.waiting)
    FREE.labels(name).set_function(lambda: line.free)


def is_quick(path: str) -> bool:
    """What the server of an application, without its secret, may ask often for everybody."""
    return path == "/userinfo" or is_light(path)


def is_light(path: str) -> bool:
    return path == "/jwks.json" or path.startswith(("/.well-known/", "/assets/"))


def again(content: bytes, receive: Receive) -> Receive:
    """The body that was read already, then what comes after it.

    Only for a body that was read: who sends a file listens for the end of the connection, and
    stops when a second body comes.
    """
    given = False

    async def next_one() -> Message:
        nonlocal given
        if given:
            return await receive()
        given = True
        return {"type": "http.request", "body": content, "more_body": False}

    return next_one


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
    headers = {**HEADERS, "Connection": "close", "Cache-Control": "no-store"}
    if status in {429, 503}:
        headers["Retry-After"] = str(AGAIN)
    text = "The request is refused."
    if status in {429, 503}:
        text = "Too many requests now. Try again in some seconds."
    await PlainTextResponse(text, status, headers)(scope, receive, send)
