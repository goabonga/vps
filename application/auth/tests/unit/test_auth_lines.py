# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Who has a place, who waits, and who leaves."""

import asyncio
from collections.abc import Awaitable, Callable

import pytest

from vps_auth.web import lines
from vps_auth.web.lines import Full, Line


class Crowd:
    """Requests that keep their place until they are told to leave."""

    def __init__(self, line: Line) -> None:
        self.line = line
        self.inside: list[str] = []
        self.refused: list[tuple[str, bool]] = []
        self.done: dict[str, asyncio.Event] = {}
        self.tasks: dict[str, asyncio.Task[None]] = {}

    async def come(self, *requests: str, most: int = 100) -> None:
        """a1, a2: of the caller a."""
        for name in requests:
            self.done[name] = asyncio.Event()
            self.tasks[name] = asyncio.create_task(self.ask(name, most))
            await asyncio.sleep(0)
        await asyncio.sleep(0.01)

    async def ask(self, name: str, most: int) -> None:
        try:
            async with self.line.place((name[0], most)):
                self.inside.append(name)
                await self.done[name].wait()
        except Full as full:
            self.refused.append((name, full.own))

    async def leave(self, *requests: str) -> None:
        for name in requests:
            self.done[name].set()
            await asyncio.sleep(0.01)


def run(scene: Callable[[], Awaitable[None]]) -> None:
    async def play() -> None:
        await scene()

    asyncio.run(play())


def test_the_places_go_round_the_callers() -> None:
    async def scene() -> None:
        crowd = Crowd(Line(1, 10))
        await crowd.come("a1", "a2", "a3", "a4", "b1", "c1", "c2")
        # b and c had none yet: they go first. Then each one in its turn.
        await crowd.leave("a1", "b1", "c1", "a2", "c2", "a3", "a4")
        assert crowd.inside == ["a1", "b1", "c1", "a2", "c2", "a3", "a4"]
        assert crowd.line.free == 1 and not crowd.line.counts

    run(scene)


def test_who_has_the_most_leaves_for_who_comes() -> None:
    async def scene() -> None:
        crowd = Crowd(Line(1, 4))
        await crowd.come("a1", "a2", "a3", "a4", "a5", "b1", "c1")
        assert set(crowd.refused) == {("a5", False), ("a4", False)}
        # a has a place already. Once the others have as many, who comes is refused.
        await crowd.come("d1", "e1", "f1")
        assert {name for name, _ in crowd.refused[2:]} == {"a3", "a2", "f1"}
        await crowd.leave("a1", "b1", "c1", "d1", "e1")
        assert crowd.inside == ["a1", "b1", "c1", "d1", "e1"]

    run(scene)


def test_nobody_waits_for_a_place_that_comes_too_late(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def scene() -> None:
        monkeypatch.setattr(lines, "PATIENCE", 0.2)
        crowd = Crowd(Line(1, 100))
        names = [f"{letter}1" for letter in "abcdefghijklmnopqrstuvw"]
        await crowd.come(*names)
        assert not crowd.refused
        # A place comes every 0.05 seconds: four can wait.
        for name in names[:20]:
            await asyncio.sleep(0.04)
            await crowd.leave(name)
        await crowd.come(*"ABCDEFGH")
        assert 2 <= crowd.line.waiting <= 5 and len(crowd.refused) >= 5
        # The ones that wait keep their order.
        await crowd.leave("u1", "v1", "w1")
        assert crowd.inside[-3:] == ["v1", "w1", "A"]

    run(scene)


def test_who_comes_now_passes_the_ones_that_never_stop() -> None:
    async def scene() -> None:
        crowd = Crowd(Line(1, 6))
        # Seven addresses that ask again each time that they are answered.
        await crowd.come("a0", "b0", "c0", "d0", "e0", "f0", "g0")
        for number in range(1, 15):
            name = crowd.inside[-1]
            await crowd.leave(name)
            await crowd.come(f"{name[0]}{chr(65 + number)}")
        assert crowd.line.waiting == 6
        await crowd.come("z1")
        assert "z1" not in [name for name, _ in crowd.refused]
        await crowd.leave(crowd.inside[-1])
        if crowd.inside[-1] != "z1":
            # It was the place that is given in turn.
            await crowd.leave(crowd.inside[-1])
        assert crowd.inside[-1] == "z1"

    run(scene)


def test_what_somebody_had_is_forgotten() -> None:
    line = Line(1, 1)
    for number in range(1000):
        line.count(str(number), 100.0)
    line.count("a", 130.0)
    assert line.used("0") == 1
    line.count("a", 160.0)
    assert line.used("0") == 0 and len(line.had_before) == 1
    line.count("b", 1000.0)
    assert line.used("a") == 0


def test_the_next_ones_do_not_wait_for_the_end_of_the_first_ones() -> None:
    async def scene() -> None:
        crowd = Crowd(Line(1, 100))
        await crowd.come("a1", "a2", "a3", "a4", "b1", "c1", "d1", "e1")
        # Somebody new comes each time that somebody leaves.
        for number in range(40):
            await crowd.come(f"{chr(200 + number)}1")
            await crowd.leave(crowd.inside[-1])
        assert {"a2", "a3"} <= set(crowd.inside)

    run(scene)


def test_the_request_after_an_answer_is_a_first_one() -> None:
    """The one before may not have left yet."""

    async def scene() -> None:
        crowd = Crowd(Line(2, 100))
        await crowd.come("a1", "z1", "z2", "z3", "z4", "a2")
        await crowd.leave("z1", "z2")
        assert crowd.inside == ["a1", "z1", "z2", "a2"]

    run(scene)


def test_a_caller_only_has_so_many() -> None:
    async def scene() -> None:
        crowd = Crowd(Line(5, 5))
        await crowd.come("a1", "a2", "a3", "b1", most=2)
        assert crowd.refused == [("a3", True)]
        await crowd.leave("a1")
        await crowd.come("a4", most=2)
        assert crowd.inside == ["a1", "a2", "b1", "a4"]

    run(scene)


def test_nobody_waits_without_end(monkeypatch: pytest.MonkeyPatch) -> None:
    async def scene() -> None:
        monkeypatch.setattr(lines, "WAITS", 0.05)
        crowd = Crowd(Line(1, 5))
        await crowd.come("a1", "b1")
        await asyncio.sleep(0.1)
        assert crowd.refused == [("b1", False)]
        # The place was not lost with it.
        await crowd.leave("a1")
        await crowd.come("c1")
        assert crowd.inside == ["a1", "c1"]

    run(scene)


def test_a_place_is_never_lost() -> None:
    """Its request ends at the moment when the place comes, or while it waits."""

    async def scene() -> None:
        crowd = Crowd(Line(1, 5))
        await crowd.come("a1", "b1", "c1", "d1")
        crowd.tasks["c1"].cancel()
        await asyncio.sleep(0.01)
        crowd.done["a1"].set()
        await asyncio.sleep(0)
        crowd.tasks["b1"].cancel()
        await asyncio.sleep(0.01)
        await crowd.leave("d1")
        assert crowd.inside[-1] == "d1"
        assert crowd.line.free == 1
        assert not (crowd.line.waiting or crowd.line.counts)

    run(scene)
