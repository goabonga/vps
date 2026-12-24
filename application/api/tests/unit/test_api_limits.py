# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of what a stranger may ask."""

from collections.abc import Iterator

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient

from vps_api.limits import BodyLimit, RateLimit, client


def request(host: str) -> Request:
    return Request({"type": "http", "client": (host, 1), "headers": []})


@pytest.fixture
def small() -> TestClient:
    app = FastAPI()
    app.add_middleware(BodyLimit, size=10)

    @app.post("/size")
    async def size(request: Request) -> int:
        return len(await request.body())

    return TestClient(app)


def test_a_body_that_fits_arrives_whole(small: TestClient) -> None:
    assert small.post("/size", content=b"0123456789").json() == 10


def test_a_body_that_is_too_large_is_refused(small: TestClient) -> None:
    response = small.post("/size", content=b"0123456789a")

    assert response.status_code == 413
    assert "10 bytes" in response.json()["detail"]


def test_a_body_without_a_length_is_counted_too(small: TestClient) -> None:
    def parts() -> Iterator[bytes]:
        for _ in range(4):
            yield b"1234"

    assert small.post("/size", content=parts()).status_code == 413


def test_the_last_request_is_refused_and_says_when_to_come_back() -> None:
    app = FastAPI()
    limit = RateLimit(2, 60)
    app.get("/", dependencies=[Depends(limit)])(lambda: "ok")
    caller = TestClient(app)

    answers = [caller.get("/") for _ in range(3)]

    assert [answer.status_code for answer in answers] == [200, 200, 429]
    assert 0 < int(answers[-1].headers["Retry-After"]) <= 61


def test_each_client_has_its_own_count(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 1000.0
    monkeypatch.setattr("vps_api.limits.time.monotonic", lambda: now)
    limit = RateLimit(1, 60)
    limit(request("192.0.2.1"))
    limit(request("192.0.2.2"))

    now = 1061.0
    limit(request("192.0.2.1"))

    assert list(limit.periods) == ["192.0.2.1"], "the one that is over is forgotten"


def test_the_memory_of_the_clients_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(RateLimit, "CLIENTS", 3)
    limit = RateLimit(1, 60)
    for number in range(20):
        limit(request(f"192.0.2.{number}"))

    assert len(limit.periods) <= 4


def test_an_ipv6_network_is_one_client() -> None:
    assert client(request("2001:db8::1")) == client(request("2001:db8::2"))
    assert client(request("2001:db8::1")) != client(request("2001:db8:0:1::1"))
