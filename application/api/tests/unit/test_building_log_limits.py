# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of what limits the requests."""

import pytest
from fastapi import HTTPException

from vps_api.building_log.limits import Limiter, Rate


def test_the_limiter_counts_by_key_and_forgets() -> None:
    now = 0.0
    limiter = Limiter(clock=lambda: now)
    rate = Rate(2, 60)
    for key in ("a", "a", "b"):
        limiter.hit("write", key, rate)

    with pytest.raises(HTTPException) as refused:
        limiter.hit("write", "a", rate)
    assert refused.value.status_code == 429
    assert refused.value.headers == {"Retry-After": "61"}
    now = 60.0
    limiter.hit("write", "a", rate)


def test_the_limiter_does_not_fill_the_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Limiter, "MAX_KEYS", 10)
    limiter = Limiter()
    for number in range(100):
        limiter.hit("read", str(number), Rate(1, 60))

    assert len(limiter._counts) == 10
