# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the register: what needs no database."""

import asyncio

import pytest
from fastapi import HTTPException, Request

from vps_api.greffier.limits import ADDRESSES, RateLimit


def call(limit: RateLimit, address: str) -> None:
    scope = {"type": "http", "client": (address, 1), "headers": []}
    asyncio.run(limit(Request(scope)))


def test_an_address_that_calls_too_often_waits_for_the_next_minute() -> None:
    now = 90.0
    limit = RateLimit(2, clock=lambda: now)
    call(limit, "a")
    call(limit, "a")

    with pytest.raises(HTTPException) as refused:
        call(limit, "a")
    assert refused.value.status_code == 429
    assert refused.value.headers == {"Retry-After": "30"}
    call(limit, "b")
    now = 120.0
    call(limit, "a")


def test_many_addresses_do_not_fill_the_memory() -> None:
    limit = RateLimit(2, clock=lambda: 0.0)
    limit.counts = {str(number): 1 for number in range(ADDRESSES)}

    call(limit, "new")

    assert limit.counts == {"new": 1}
