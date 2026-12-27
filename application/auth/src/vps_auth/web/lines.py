# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Who is answered first when more people ask than the service can answer.

A line has some places, and others wait for one. Who had the fewest places in the last minute
goes first: somebody who comes now passes the ones that never stop, as many as they are. One
place in four is given in turn, so that nobody waits for the end of the others. When too many
wait, the one that leaves is of the caller that has the most.
"""

import asyncio
import threading
import time
from collections import Counter, OrderedDict, deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from math import inf

# Seconds in a line. After that, the person has already loaded the page again.
WAITS = 5.0
# Nobody waits for a place that would come later than that, at the pace of the last ones: they
# are refused at once. Else each one would get its place when it is too late.
PATIENCE = 3.0
# Seconds. The places are counted for this period and the one before.
PERIOD = 30.0


class Full(Exception):
    """Refused before anything was done. own: because of what the caller itself has here."""

    def __init__(self, own: bool) -> None:
        super().__init__()
        self.own = own


class Ticket:
    """One request that waits."""

    def __init__(self) -> None:
        self.answer: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        # Whether it has a place, or was refused. Nothing while it waits.
        self.given: bool | None = None

    def give(self, place: bool) -> None:
        self.given = place
        self.answer.get_loop().call_soon_threadsafe(self.tell)

    def tell(self) -> None:
        if not self.answer.done():
            self.answer.set_result(bool(self.given))


class Line:
    def __init__(self, places: int, waiting: int) -> None:
        self.free, self.most = places, waiting
        self.callers: OrderedDict[str, deque[Ticket]] = OrderedDict()
        # The places that each caller had, in this period and in the one before.
        self.had: Counter[str] = Counter()
        self.had_before: Counter[str] = Counter()
        self.since = 0.0
        # Seconds between two places that somebody waited for, and when the last one came.
        self.pace = 0.0
        self.last: float | None = None
        self.given = 0
        self.waiting = 0
        # Of each caller, with a place or not.
        self.counts: Counter[str] = Counter()
        self.lock = threading.Lock()

    @asynccontextmanager
    async def place(self, *names: tuple[str, int]) -> AsyncIterator[None]:
        """names: who calls, and how many requests each may have here. The last one is the
        caller for the turns: a network, when who has it can choose any address in it."""
        with self.lock:
            if any(self.counts[name] >= most for name, most in names):
                raise Full(own=True)
            ticket = self.enter(names[-1][0])
            self.counts.update(name for name, _ in names)
        try:
            if ticket:
                await self.wait(ticket, names[-1][0])
            try:
                yield
            finally:
                with self.lock:
                    self.leave()
        finally:
            with self.lock:
                for name, _ in names:
                    self.counts[name] -= 1
                    if not self.counts[name]:
                        del self.counts[name]

    def enter(self, caller: str) -> Ticket | None:
        """A place at once, or a ticket."""
        if self.free:
            self.free -= 1
            self.count(caller, time.monotonic())
            return None
        if self.waiting >= min(self.most, PATIENCE / self.pace if self.pace else inf):
            most = max(self.callers, key=self.weight)
            if self.weight(most) <= self.weight(caller) + 1:
                raise Full(own=False)
            self.remove(most, self.callers[most][-1])
        ticket = Ticket()
        self.callers.setdefault(caller, deque()).append(ticket)
        self.waiting += 1
        return ticket

    def used(self, caller: str) -> int:
        return self.had[caller] + self.had_before[caller]

    def weight(self, caller: str) -> int:
        return self.used(caller) + len(self.callers.get(caller, ()))

    def count(self, caller: str, now: float) -> None:
        if now - self.since >= PERIOD:
            late = now - self.since >= 2 * PERIOD
            self.had_before = Counter() if late else self.had
            self.had, self.since = Counter(), now
        self.had[caller] += 1

    def remove(self, caller: str, ticket: Ticket, place: bool = False) -> None:
        tickets = self.callers[caller]
        tickets.remove(ticket)
        if not tickets:
            del self.callers[caller]
        self.waiting -= 1
        ticket.give(place)

    def leave(self) -> None:
        """The place goes to who had the fewest, or to the next one in turn."""
        if not self.callers:
            self.free += 1
            self.last = None
            return
        now = time.monotonic()
        if self.last is not None:
            self.pace += (now - self.last - self.pace) / 10
        self.last = now
        self.given += 1
        if self.given % 4:
            caller = min(self.callers, key=self.used)
        else:
            caller = next(iter(self.callers))
        self.count(caller, now)
        self.remove(caller, self.callers[caller][0], place=True)
        if caller in self.callers:
            self.callers.move_to_end(caller)

    async def wait(self, ticket: Ticket, caller: str) -> None:
        try:
            async with asyncio.timeout(WAITS):
                await ticket.answer
        except BaseException as error:
            with self.lock:
                if ticket.given is None:
                    self.remove(caller, ticket)
                elif ticket.given:
                    # The place came at the same moment: it goes to the next one.
                    self.leave()
            if isinstance(error, TimeoutError):
                raise Full(own=False) from error
            raise
        if not ticket.given:
            raise Full(own=False)
