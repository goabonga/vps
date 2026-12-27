# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the limits of size and of rate."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from vps_api.veillee.limits import MAX_REQUEST, BodyLimit, Limiter, Rate


def test_a_rate_starts_again_with_the_next_window() -> None:
    now = 1000.0
    limiter = Limiter(lambda: now)
    rate = Rate(2, 100)

    limiter.hit("sort", "a", rate)
    limiter.hit("sort", "a", rate)
    with pytest.raises(HTTPException) as refused:
        limiter.hit("sort", "a", rate)
    assert refused.value.status_code == 429
    # Somebody else, and something else, are counted apart.
    limiter.hit("sort", "b", rate)
    limiter.hit("space", "a", rate)

    now = 1100.0
    limiter.hit("sort", "a", rate)


def test_the_counts_do_not_grow_for_ever() -> None:
    limiter = Limiter()

    for number in range(Limiter.MAX_KEYS + 500):
        limiter.hit("sort", str(number), Rate(1, 600))

    assert len(limiter._counts) <= Limiter.MAX_KEYS


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.add_middleware(BodyLimit)

    @app.post("/")
    async def size(request: Request) -> int:
        return len(await request.body())

    return TestClient(app)


@pytest.mark.parametrize("announced", [True, False])
def test_a_body_is_limited_even_when_its_size_is_not_said(
    client: TestClient, announced: bool
) -> None:
    def sent(size: int) -> bytes | Iterator[bytes]:
        return b"x" * size if announced else iter([b"x" * (size // 4)] * 4)

    assert client.post("/", content=sent(MAX_REQUEST)).json() == MAX_REQUEST
    refused = client.post("/", content=sent(MAX_REQUEST + 4))
    assert refused.status_code == 413
    assert refused.json()["detail"]["code"] == "too_large"
