# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the limits."""

import pytest
from fastapi import HTTPException, Request

from vps_api.chevetre.limits import MAX_REQUEST, BodyLimit, Limiter, Rate


def request(address: str = "192.0.2.1") -> Request:
    return Request({"type": "http", "client": (address, 1234), "headers": []})


def test_a_client_waits_for_the_next_window() -> None:
    clock = [100.0]
    limiter = Limiter(lambda: clock[0])
    rate = Rate(2, 60)

    limiter.hit("sign-in", request(), rate)
    limiter.hit("sign-in", request(), rate)
    with pytest.raises(HTTPException) as error:
        limiter.hit("sign-in", request(), rate)
    assert error.value.status_code == 429
    assert error.value.headers == {"Retry-After": "21"}

    limiter.hit("sign-in", request("192.0.2.2"), rate)
    limiter.hit("other", request(), rate)
    clock[0] = 121
    limiter.hit("sign-in", request(), rate)


def test_the_memory_of_the_counts_is_bounded() -> None:
    limiter = Limiter()
    limiter.MAX_KEYS = 10

    for number in range(50):
        limiter.hit("sign-in", request(f"192.0.2.{number}"), Rate(1, 60))

    assert len(limiter.counts) == 10


@pytest.mark.anyio
async def test_a_large_body_stops_before_its_end() -> None:
    read = 0

    async def receive() -> dict[str, object]:
        nonlocal read
        read += 1
        return {"type": "http.request", "body": b"a" * 10_000, "more_body": True}

    async def app(scope: object, receive: object, send: object) -> None:
        while True:
            await receive()  # type: ignore[operator]

    async def send(message: object) -> None: ...

    scope = {"type": "http", "path": "/api/chevetre/catalogue"}
    with pytest.raises(HTTPException) as error:
        await BodyLimit(app)(scope, receive, send)
    assert error.value.status_code == 413
    assert read == MAX_REQUEST // 10_000 + 1


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"
