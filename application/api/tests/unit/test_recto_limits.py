# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of what protects the service."""

import asyncio

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from vps_api.main import create_app
from vps_api.recto import sandbox
from vps_api.recto.example import cii
from vps_api.recto.limits import Limiter, Rate
from vps_api.recto.routes import CHECKS, MAX_WAITING, Reading
from vps_bdd.engine import create_engine, create_sessions

# Nothing listens there.
SESSIONS = create_sessions(
    create_engine({"DATABASE_URL": "postgresql://vps@127.0.0.1:1/vps"})
)


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app([], SESSIONS))


def test_a_check_needs_no_database(client: TestClient) -> None:
    response = client.post("/api/recto/check", content=cii(True).encode())

    assert response.status_code == 200
    assert response.json()["faults"] == []
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    ("content", "status", "code"),
    [
        (b"", 422, "empty"),
        (b"hello", 422, "unknown_file"),
        (b"<a>", 422, "xml_broken"),
        (b"a" * (sandbox.MAX_FILE + 1), 413, "too_large"),
    ],
)
def test_a_refusal_has_a_code(
    client: TestClient, content: bytes, status: int, code: str
) -> None:
    response = client.post("/api/recto/check", content=content)

    assert (response.status_code, response.json()["detail"]["code"]) == (status, code)


def test_a_small_route_takes_no_large_body(client: TestClient) -> None:
    response = client.post("/api/recto/logs", json={"name": "a" * 20_000})

    assert response.status_code == 413


def test_too_many_checks_are_refused(client: TestClient) -> None:
    for _ in range(CHECKS.count):
        client.post("/api/recto/check", content=b"")

    response = client.post("/api/recto/check", content=b"")

    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0


def test_a_logbook_without_its_database_is_unavailable(client: TestClient) -> None:
    response = client.post("/api/recto/logs", json={"name": "Tool"})

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "unavailable"


def test_a_refused_name_is_not_repeated(client: TestClient) -> None:
    response = client.post("/api/recto/logs", json={"name": "private\u0000"})

    assert response.status_code == 422
    assert "private" not in response.text


def test_the_examples_are_served(client: TestClient) -> None:
    response = client.get("/api/recto/examples/workshop-corrected.pdf")

    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF-")
    assert client.get("/api/recto/examples/other.pdf").status_code == 404


def test_the_limiter_starts_again_with_time() -> None:
    now = [0.0]
    limiter = Limiter(lambda: now[0])
    limiter.hit("a", "one", Rate(1, 60))
    limiter.hit("a", "two", Rate(1, 60))
    with pytest.raises(HTTPException) as refused:
        limiter.hit("a", "one", Rate(1, 60))
    assert refused.value.headers == {"Retry-After": "61"}

    now[0] = 60
    limiter.hit("a", "one", Rate(1, 60))


def test_the_queue_is_short() -> None:
    async def crowd() -> list[object]:
        reading = Reading()

        async def one() -> None:
            async with reading.turn():
                await asyncio.sleep(0.01)

        # One reads, then the queue fills, then the last one is refused.
        people = [one() for _ in range(MAX_WAITING + 2)]
        return await asyncio.gather(*people, return_exceptions=True)

    results = asyncio.run(crowd())

    assert [type(one) for one in results if one] == [HTTPException]
