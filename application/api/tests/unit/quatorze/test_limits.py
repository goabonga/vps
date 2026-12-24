# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of what one visitor may ask."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from vps_api.quatorze.errors import Refused
from vps_api.quatorze.limits import MAX_BODY, BodyLimit, Limiter, visitor


def test_a_limiter_refuses_then_forgets() -> None:
    clock = [0.0]
    limiter = Limiter(2, 60, lambda: clock[0])
    limiter.take("a")
    limiter.take("a")
    limiter.take("b")

    with pytest.raises(Refused) as error:
        limiter.take("a")
    assert error.value.details == {"seconds": 61}

    clock[0] = 60
    limiter.take("a")
    assert limiter.counts == {"a": 1}


def test_an_ipv6_network_is_one_visitor() -> None:
    assert visitor("2001:db8::1") == visitor("2001:db8::ffff:2")
    assert visitor("2001:db8::1") != visitor("2001:db8:0:1::1")
    assert visitor("::ffff:192.0.2.1") == visitor("192.0.2.1") == "192.0.2.1"
    assert visitor(None) == visitor("testclient") == "unknown"


def test_a_long_body_is_refused_before_it_is_read() -> None:
    app = FastAPI()
    app.add_middleware(BodyLimit)

    @app.post("/")
    def accept() -> str:
        return "read"

    def pieces() -> Iterator[bytes]:
        yield b"x"

    client = TestClient(app)
    assert client.post("/", content=b"x" * MAX_BODY).status_code == 200
    assert client.post("/", content=b"x" * (MAX_BODY + 1)).status_code == 413
    assert client.post("/", content=pieces()).status_code == 411
