# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The connections, on real sockets: what waits is closed, and keeps nobody out."""

import asyncio
import re
import socket
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from typing import Any

import pytest
from auth_world import API, SECRETS, World
from fastapi import FastAPI

from vps_auth.main import make_server
from vps_auth.web import connections

Serve = Callable[..., int]
FORM = "Content-Type: application/x-www-form-urlencoded\r\n"


@pytest.fixture
def serve() -> Iterator[Serve]:
    running = []

    def start(app: Any, most: int = 50, one: int | None = None) -> int:
        listening = socket.create_server(("127.0.0.1", 0))
        server = make_server(app, "127.0.0.1", 0, most, one)
        thread = threading.Thread(target=server.run, args=([listening],))
        thread.start()
        running.append((server, thread))
        while not server.started:
            time.sleep(0.01)
        return int(listening.getsockname()[1])

    yield start
    for server, thread in running:
        server.should_exit = True
        thread.join()


def connect(port: int, content: str = "") -> socket.socket:
    opened = socket.create_connection(("127.0.0.1", port), timeout=10)
    opened.sendall(content.encode())
    return opened


def rest(opened: socket.socket) -> bytes:
    """What comes until the other side closes. A TimeoutError when it does not."""
    content = b""
    with closing(opened):
        try:
            while part := opened.recv(65536):
                content += part
        except ConnectionError:
            pass
    return content


def ask(port: int, path: str, more: str = "") -> int:
    more = more or "X-Forwarded-For: 192.0.2.1\r\n"
    head = f"GET {path} HTTP/1.1\r\nHost: a.test\r\nConnection: close\r\n{more}\r\n"
    content = rest(connect(port, head))
    return int(content.split(b" ")[1]) if content else 0


def is_open(opened: socket.socket) -> bool:
    opened.setblocking(False)
    try:
        while opened.recv(65536):
            pass
        return False
    except BlockingIOError:
        return True
    except ConnectionError:
        return False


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
    monkeypatch.setattr(connections, "RATE", 10.0)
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


def test_the_addresses_that_are_gone_are_forgotten(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(connections, "RATE", 1e6)
    gate = connections.Gate(FastAPI())
    assert not any(gate.turn(str(number)) for number in range(20_000))
    assert len(gate.used_until) <= 5001
