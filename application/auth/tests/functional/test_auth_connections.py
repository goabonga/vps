# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The connections, on real sockets: what waits is closed, and keeps nobody out."""

import asyncio
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from auth_sockets import FORM, Serve, ask, connect, is_open, rest
from auth_world import API, SECRETS, World
from fastapi import FastAPI

from vps_auth.web import connections


@pytest.mark.parametrize("port", ["public", "internal"])
@pytest.mark.parametrize(
    "start",
    [
        "",
        "GET /jwks.json HTT",
        "GET /health HTTP/1.1\r\nHost: a.test\r\n\r\n",
        f"POST /health HTTP/1.1\r\nHost: a.test\r\n{FORM}Content-Length: 9999\r\n\r\n",
    ],
    ids=["silent", "first", "second", "body that nobody reads"],
)
def test_a_request_that_never_ends_is_closed(
    world: World, serve: Serve, monkeypatch: pytest.MonkeyPatch, port: str, start: str
) -> None:
    monkeypatch.setattr(connections, "REQUEST_LASTS", 0.6)
    opened = connect(serve(getattr(world, port)), start)
    since = time.monotonic()
    time.sleep(0.2)
    # A byte from time to time does not make it longer.
    try:
        while time.monotonic() - since < 5:
            if start:
                opened.sendall(b"a")
            else:
                assert opened.recv(1) == b""
                break
            time.sleep(0.05)
    except ConnectionError:
        pass
    assert time.monotonic() - since < 2
    opened.close()


def test_a_kept_connection_is_closed(
    world: World, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(connections, "IDLE_LASTS", 0.3)
    head = (
        "GET /jwks.json HTTP/1.1\r\nHost: a.test\r\nX-Forwarded-For: 192.0.2.1\r\n\r\n"
    )
    opened = connect(serve(world.public), head)
    since = time.monotonic()
    assert rest(opened).startswith(b"HTTP/1.1 200")
    assert time.monotonic() - since < 2


def test_slow_connections_keep_nobody_out(world: World, serve: Serve) -> None:
    """All from one address, as behind the gateway. The probes and the checks have a port of
    their own, where they are not kept out either."""
    ports = [serve(world.public, most=20), serve(world.internal, most=20)]
    tokens = world.tokens(world.signed_in())["access_token"]
    body = f"token={tokens}&client_id={API}&client_secret={SECRETS[API]}"
    check = (
        f"POST /introspect HTTP/1.1\r\nHost: a.test\r\nConnection: close\r\n{FORM}"
        f"Content-Length: {len(body)}\r\n\r\n{body}"
    )
    starts = [
        "",
        "GET / HTTP/1.1\r\nHost:",
        f"POST /token HTTP/1.1\r\nHost: a\r\n{FORM}",
    ]
    starts.append(f"{starts[2]}Content-Length: 100\r\n\r\na")
    slow = []
    for number in range(120):
        for port in ports:
            slow.append(connect(port, starts[number % len(starts)]))
        if number % 10 == 0:
            assert ask(ports[0], "/jwks.json") == 200
            assert ask(ports[1], "/health") == ask(ports[1], "/ready") == 200
            assert b'"active":true' in rest(connect(ports[1], check))
    time.sleep(0.2)
    assert sum(is_open(item) for item in slow) <= 40
    for item in slow:
        item.close()


async def wait_a_little(scope: Any, receive: Any, send: Any) -> None:
    if scope["type"] == "http":
        await asyncio.sleep(1)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"done"})


def test_what_is_being_answered_is_not_closed(
    serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(connections, "REQUEST_LASTS", 0.3)
    port = serve(wait_a_little, most=2)
    head = "GET / HTTP/1.1\r\nHost: a.test\r\nConnection: close\r\n\r\n"
    first = [connect(port, head) for _ in range(2)]
    time.sleep(0.2)
    # No place for one more, and nothing that waits.
    assert ask(port, "/") == 0
    for opened in first:
        assert rest(opened).endswith(b"done\r\n0\r\n\r\n")
    assert ask(port, "/") == 200


async def much(scope: Any, receive: Any, send: Any) -> None:
    if scope["type"] == "http":
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"a" * 30_000_000})


def test_an_answer_that_nobody_reads_is_closed(
    serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(connections, "ANSWER_LASTS", 0.5)
    head = "GET / HTTP/1.1\r\nHost: a.test\r\nConnection: close\r\n\r\n"
    opened = connect(serve(much), head)
    time.sleep(1)
    assert len(rest(opened)) < 30_000_000


def test_one_address_does_not_take_every_connection(serve: Serve) -> None:
    """Without a proxy. Its own oldest one leaves first."""
    port = serve(wait_a_little, most=50, one=3)
    slow = [connect(port) for _ in range(10)]
    time.sleep(0.2)
    assert [is_open(item) for item in slow] == [False] * 7 + [True] * 3
    assert ask(port, "/") == 200
    for item in slow:
        item.close()


def test_one_person_behind_the_proxy_leaves_room_for_the_others(
    world: World, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(connections, "MOST_FOR_ONE", 5)
    port = serve(world.public)
    one, other = "X-Forwarded-For: 192.0.2.7\r\n", "X-Forwarded-For: 192.0.2.8\r\n"
    head = (
        f"POST /token HTTP/1.1\r\nHost: a.test\r\n{one}{FORM}Content-Length: 9\r\n\r\n"
    )
    slow = [connect(port, head) for _ in range(5)]
    time.sleep(0.2)
    assert ask(port, "/jwks.json", one) == 429
    assert ask(port, "/jwks.json", other) == 200
    for item in slow:
        item.close()
    time.sleep(0.2)
    assert ask(port, "/jwks.json", one) == 200


@pytest.mark.parametrize("path", ["/token", "/unknown", "/health", "/assets/a.css"])
@pytest.mark.parametrize("port", ["public", "internal"])
@pytest.mark.parametrize(
    "lengths",
    [
        "Content-Length: 5\r\nTransfer-Encoding: chunked\r\n",
        "transfer-encoding:\tChunked\r\ncontent-length: 5\r\n",
    ],
)
def test_a_request_with_two_lengths_ends_the_connection(
    world: World, serve: Serve, path: str, port: str, lengths: str
) -> None:
    """RFC 9112, 6.1."""
    next_one = "GET /jwks.json HTTP/1.1\r\nHost: a.test\r\n\r\n"
    head = f"POST {path} HTTP/1.1\r\nHost: a.test\r\n{FORM}{lengths}\r\n0\r\n\r\n"
    content = rest(connect(serve(getattr(world, port)), head + next_one))
    assert re.findall(rb"HTTP/1.1 (\d+)", content) == [b"400"]
    assert b"connection: close" in content.lower()


def test_an_old_request_has_no_chunks(world: World, serve: Serve) -> None:
    head = "POST /token HTTP/1.0\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n"
    assert b" 400 " in rest(connect(serve(world.public), head))


@pytest.mark.parametrize("path", ["/jwks.json", "/unknown?" + "a" * 40_000])
def test_a_long_head_is_refused(world: World, serve: Serve, path: str) -> None:
    more = "Cookie: a=" + "b" * 40_000 + "\r\n" if path == "/jwks.json" else ""
    assert ask(serve(world.public), path, more) in {400, 431}


def test_a_caller_that_is_too_fast_leaves_time_for_the_others(
    world: World, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(connections, "TOGETHER", 10)
    world.limit(requests_a_second=10)
    port = serve(world.public)
    one, other = "X-Forwarded-For: 192.0.2.7\r\n", "X-Forwarded-For: 192.0.2.8\r\n"
    since = time.monotonic()
    with ThreadPoolExecutor(10) as pool:
        asked = [pool.submit(ask, port, "/jwks.json", one) for _ in range(40)]
        time.sleep(0.3)
        assert ask(port, "/jwks.json", other) == 200
        assert not all(item.done() for item in asked)
        # Nothing is refused: 10 at once, then 10 in a second.
        assert {item.result() for item in asked} == {200}
    assert time.monotonic() - since > 2.9


def test_a_stranger_waits_sooner_for_what_reaches_the_database(
    world: World, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(connections, "TOGETHER", 2)
    known = world.signed_in()
    cookie = "; ".join(f"{name}={value}" for name, value in known.cookies.items())
    world.limit(pages_a_second=5)
    port, one = serve(world.public), "X-Forwarded-For: 192.0.2.7\r\n"

    def lasts(path: str, more: str) -> float:
        since = time.monotonic()
        assert {ask(port, path, more) for _ in range(12)} <= {200, 303}
        return time.monotonic() - since

    # Two at once, then 5 in a second.
    assert lasts("/sign-in", one) > 1.8
    assert lasts("/sign-in", f"{one}Cookie: {cookie}\r\n") < 1.5
    assert lasts("/jwks.json", one) < 1.5


def test_a_large_network_has_a_few_times_what_one_address_has(
    world: World, serve: Serve, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(connections, "TOGETHER", 2)
    world.limit(pages_a_second=2)
    port, since = serve(world.public), time.monotonic()
    for number in range(20):
        more = f"X-Forwarded-For: 2001:db8:7:{number:x}::1\r\n"
        assert ask(port, "/sign-in", more) == 200
    # Each address comes once. Together, two at once, then 4 times 2 in a second.
    assert time.monotonic() - since > 2


def test_the_addresses_that_are_gone_are_forgotten() -> None:
    gate = connections.Gate(FastAPI())
    assert not any(gate.turn(str(number), 1e6) for number in range(20_000))
    assert len(gate.used_until) <= 5001
