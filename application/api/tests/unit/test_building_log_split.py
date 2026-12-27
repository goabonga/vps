# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the shares: properties that hold for any building, then the rule by hand."""

import random
from collections.abc import Iterator
from fractions import Fraction

import pytest

from vps_api.building_log.split import split


def buildings(count: int) -> Iterator[tuple[int, list[int]]]:
    """Amounts and shares of every size, the same at each run."""
    dice = random.Random(1965)  # noqa: S311
    while count:
        largest = 10 ** dice.randint(0, 7)
        shares = [dice.randint(0, largest) for _ in range(dice.randint(1, 50))]
        amount = dice.randint(1, 10 ** dice.randint(1, 9)) * dice.choice((-1, 1))
        if sum(shares):
            count -= 1
            yield amount, shares


def cents(amount: int, shares: list[int]) -> list[int]:
    return [part.cents for part in split(amount, shares)]


def test_the_parts_always_add_up_to_the_amount() -> None:
    for amount, shares in buildings(20_000):
        assert sum(cents(amount, shares)) == amount, (amount, shares)


def test_no_part_is_a_whole_cent_away_from_the_exact_value() -> None:
    for amount, shares in buildings(3_000):
        for share, part in zip(shares, cents(amount, shares), strict=True):
            exact = Fraction(amount * share, sum(shares))
            assert abs(part - exact) < 1, (amount, shares)


def test_a_lot_without_a_share_owes_nothing() -> None:
    for amount, shares in buildings(3_000):
        for share, part in zip(shares, cents(amount, shares), strict=True):
            assert share or not part, (amount, shares)


def test_a_larger_share_never_owes_less() -> None:
    for amount, shares in buildings(3_000):
        pairs = sorted(zip(shares, cents(abs(amount), shares), strict=True))
        for (small, less), (large, more) in zip(pairs, pairs[1:], strict=False):
            assert small == large or less <= more, (amount, shares)


def test_a_refund_cancels_its_expense() -> None:
    for amount, shares in buildings(3_000):
        refund = [-part for part in cents(-amount, shares)]
        assert cents(amount, shares) == refund, (amount, shares)


def test_thousandths_or_ten_thousandths_do_not_change_the_parts() -> None:
    for amount, shares in buildings(1_000):
        assert cents(amount, shares) == cents(amount, [10 * share for share in shares])


def test_the_steps_explain_the_result() -> None:
    for amount, shares in buildings(3_000):
        total, parts = sum(shares), split(amount, shares)
        for part in parts:
            before = abs(part.cents) - part.extra
            assert before * total + part.remainder == abs(amount) * part.share
        served = [part.remainder for part in parts if part.extra]
        others = [part.remainder for part in parts if not part.extra]
        assert min(served, default=total) >= max(others, default=0)


def test_the_rule_by_hand() -> None:
    """100.00 between 3 equal lots: 33.33 each, and the cent left goes to the first one."""
    assert cents(10_000, [1, 1, 1]) == [3334, 3333, 3333]
    # 10.01 on 187, 402 and 411 thousandths: 187.187, 402.402 and 411.411 cents.
    assert cents(1001, [187, 402, 411]) == [187, 402, 412]


@pytest.mark.parametrize("shares", [[], [0, 0], [3, -1]])
def test_shares_that_mean_nothing_are_refused(shares: list[int]) -> None:
    with pytest.raises(ValueError, match="shares"):
        split(100, shares)
