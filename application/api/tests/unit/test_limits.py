# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the limits and of the errors, without a database."""

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from vps_api.limits import MAX_REQUEST, Limiter, Rate
from vps_api.main import create_app
from vps_bdd.engine import create_engine, create_sessions

# Nothing listens there.
SESSIONS = create_sessions(
    create_engine({"DATABASE_URL": "postgresql://vps@127.0.0.1:1/vps"})
)


def test_a_rate_is_counted_by_key_and_by_window() -> None:
    now = 100.0
    limiter = Limiter(clock=lambda: now)
    rate = Rate(2, 60)
    for key in ("one", "one", "two"):
        limiter.hit("test", key, rate)

    with pytest.raises(HTTPException) as refused:
        limiter.hit("test", "one", rate)
    assert refused.value.status_code == 429
    assert refused.value.headers == {"Retry-After": "21"}

    now = 121.0
    limiter.hit("test", "one", rate)


def test_the_memory_of_the_limiter_is_bounded() -> None:
    limiter = Limiter()
    limiter.MAX_KEYS = 10
    for key in range(100):
        limiter.hit("test", str(key), Rate(1, 60))

    assert len(limiter._counts) <= 10


@pytest.fixture
def client() -> TestClient:
    app = create_app(["http://page.test"], SESSIONS)

    @app.post("/api/echo")
    def echo(body: dict[str, int]) -> int:
        return len(body)

    return TestClient(app, raise_server_exceptions=False)


def test_a_request_that_is_too_large_is_refused(client: TestClient) -> None:
    answer = client.post("/api/echo", content=b" " * (MAX_REQUEST + 1))

    assert answer.status_code == 413
    assert answer.json()["detail"]["code"] == "too_large"


@pytest.mark.parametrize(
    "body",
    [
        b'{"\\ud800": "x"}',
        b'{"a": "secret"}',
        b"[" * 60_000,
        b'{"a": NaN}',
        b"\xff\xfe",
        b"",
    ],
)
def test_a_wrong_body_is_explained_without_repeating_it(
    client: TestClient, body: bytes
) -> None:
    answer = client.post(
        "/api/echo", content=body, headers={"Content-Type": "application/json"}
    )

    assert answer.status_code in (400, 422)
    assert "secret" not in answer.text


def test_no_cache_keeps_an_answer(client: TestClient) -> None:
    assert client.get("/api/version").headers["cache-control"] == "no-store"


def test_the_page_may_send_the_secret_of_a_link(client: TestClient) -> None:
    asked = {
        "Origin": "http://page.test",
        "Access-Control-Request-Method": "PUT",
        "Access-Control-Request-Headers": "authorization,content-type",
    }
    answer = client.options("/api/version", headers=asked)

    assert answer.status_code == 200
    assert answer.headers["access-control-allow-origin"] == "http://page.test"
