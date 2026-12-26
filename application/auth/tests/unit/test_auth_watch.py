# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""When a count becomes an attack, and when it ends."""

import pytest

from vps_auth import watch
from vps_auth.watch import Sign, Watch

MANY = Sign("wrong-sign-ins", 100, 10)
SPREAD = Sign("account-guessed", 100, 4, 3)


def times(sign: Sign) -> int:
    return sign.times


def test_an_attack_begins_once_and_ends_by_itself(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(watch, "SIGNS", (MANY, SPREAD))
    seen = Watch()
    for _ in range(9):
        seen.saw(MANY, 10, 0)
    assert not seen.attacked(MANY) and not seen.changes
    for _ in range(50):
        seen.saw(MANY, 10, 1)
    assert seen.attacked(MANY) and seen.attacks(MANY) == 1
    seen.sweep(times, 150)
    assert seen.attacked(MANY)
    seen.sweep(times, 260)
    seen.sweep(times, 400)
    assert not seen.attacked(MANY)
    assert [change.began for change in seen.changes] == [True, False]
    # Nothing is left.
    seen.sweep(times, 700)
    assert not any(seen.seen.values())


def test_there_is_no_edge_between_two_periods() -> None:
    seen = Watch()
    for _ in range(9):
        seen.saw(MANY, 10, 99)
    seen.saw(MANY, 10, 101)
    seen.saw(MANY, 10, 102)
    assert seen.attacked(MANY)


def test_what_goes_on_slowly_is_not_an_attack() -> None:
    seen = Watch()
    for moment in range(0, 5000, 20):
        seen.saw(MANY, 10, moment)
    assert not seen.changes


def test_one_network_does_not_look_like_many() -> None:
    seen = Watch()
    for _ in range(100):
        seen.saw(SPREAD, 4, 0, "key", other="192.0.2.1")
    assert not seen.attacked(SPREAD, "key")
    for number in range(2):
        seen.saw(SPREAD, 4, 0, "key", other=f"198.51.100.{number}")
    assert seen.attacked(SPREAD, "key") and not seen.attacked(SPREAD, "other")


def test_the_memory_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(watch, "MOST_KEYS", 50)
    seen = Watch()
    for number in range(4):
        seen.saw(SPREAD, 4, 0, "attacked", other=str(number))
    for number in range(2000):
        seen.saw(SPREAD, 4, 1, f"key {number}", other=str(number))
        seen.saw(SPREAD, 4, 1, "attacked", other=str(number))
    keys = seen.seen[SPREAD.name]
    # Who comes with many others does not make an attack forgotten.
    assert len(keys) == 50 and seen.attacked(SPREAD, "attacked")
    assert all(len(item.others) <= 3 for item in keys.values())


def test_what_waits_to_be_written_is_bounded() -> None:
    seen = Watch()
    for number in range(watch.MOST_CHANGES * 2):
        seen.saw(Sign("list-tried", 100, 1), 1, 0, str(number))
    assert len(seen.changes) == watch.MOST_CHANGES
