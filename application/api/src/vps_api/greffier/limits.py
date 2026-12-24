# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Limits how often an address may call the register.

The counts stay in the memory of the process for a minute: no address is written anywhere.
"""

import os
import time
from collections.abc import Callable

from fastapi import HTTPException, Request

PERIOD = 60
# A setting for the tests that attack every route: they would only see refusals.
CALLS = int(os.environ.get("GREFFIER_CALLS_PER_MINUTE") or 300)
# Beyond, the counts start again: the memory stays small whoever calls.
ADDRESSES = 10_000


class RateLimit:
    """A dependency of the routes: so many calls a minute for each address."""

    def __init__(self, calls: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.calls = calls
        self.clock = clock
        self.period = 0
        self.counts: dict[str, int] = {}

    # Not a function of a thread: the counts are only touched by the event loop.
    async def __call__(self, request: Request) -> None:
        now = self.clock()
        period = int(now // PERIOD)
        if period != self.period or len(self.counts) >= ADDRESSES:
            self.period = period
            self.counts = {}
        address = request.client.host if request.client else ""
        self.counts[address] = self.counts.get(address, 0) + 1
        if self.counts[address] > self.calls:
            wait = PERIOD - int(now % PERIOD)
            raise HTTPException(
                429, "too many requests", headers={"Retry-After": str(wait)}
            )
