# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the dates of the log."""

from datetime import date

import pytest

from vps_api.building_log.rules import (
    Term,
    add_months,
    guarantee_end,
    guarantee_runs,
    next_check,
    term,
)


@pytest.mark.parametrize(
    ("day", "months", "expected"),
    [
        (date(2026, 1, 31), 1, date(2026, 2, 28)),
        (date(2024, 2, 29), 12, date(2025, 2, 28)),
        (date(2024, 2, 29), 120, date(2034, 2, 28)),
        (date(2026, 3, 31), -1, date(2026, 2, 28)),
        (date(2026, 1, 15), -1, date(2025, 12, 15)),
        (date(2026, 12, 1), 0, date(2026, 12, 1)),
    ],
)
def test_months_are_the_ones_of_the_calendar(
    day: date, months: int, expected: date
) -> None:
    assert add_months(day, months) == expected


def test_a_guarantee_runs_from_the_reception_to_the_day_before_its_end() -> None:
    received = date(2016, 6, 10)

    assert guarantee_end(received, "completion") == date(2017, 6, 10)
    assert guarantee_end(received, "equipment") == date(2018, 6, 10)
    assert guarantee_end(received, "ten_year") == date(2026, 6, 10)
    assert not guarantee_runs(received, "ten_year", date(2016, 6, 9))
    assert guarantee_runs(received, "ten_year", received)
    assert guarantee_runs(received, "ten_year", date(2026, 6, 9))
    assert not guarantee_runs(received, "ten_year", date(2026, 6, 10))


def test_a_contract_that_renews_itself_moves_its_end() -> None:
    first, end = date(2020, 1, 1), date(2020, 12, 31)

    assert term(first, end, 12, 2, date(2020, 5, 1)) == Term(
        end, date(2020, 10, 31), True
    )
    assert term(first, end, 12, 2, end) == Term(end, date(2020, 10, 31), True)
    assert term(first, end, 12, 2, date(2021, 1, 1)) == Term(
        date(2021, 12, 31), date(2021, 10, 31), True
    )


def test_an_end_of_month_stays_one_after_many_renewals() -> None:
    held = term(date(2025, 1, 1), date(2025, 1, 31), 1, 0, date(2026, 3, 1))

    assert held.ends_on == date(2026, 3, 31)


def test_the_term_found_is_always_the_first_that_is_not_over() -> None:
    start, end = date(2020, 1, 1), date(2020, 3, 30)
    for renewal in (1, 5, 12, 36):
        for offset in range(1, 3000, 7):
            on = date.fromordinal(end.toordinal() + offset)
            found = term(start, end, renewal, 0, on).ends_on
            ends = (add_months(end, count * renewal) for count in range(1, 200))
            assert found == next(day for day in ends if day >= on)


def test_a_contract_that_does_not_renew_itself_ends() -> None:
    held = term(date(2025, 1, 1), date(2025, 12, 31), 0, 0, date(2026, 1, 1))

    assert held == Term(date(2025, 12, 31), None, False)
    assert term(date(2025, 1, 1), None, 0, 0, date(2026, 1, 1)).runs
    assert not term(date(2025, 1, 1), None, 0, 0, date(2024, 1, 1)).runs


def test_a_check_comes_back_after_the_last_one() -> None:
    assert next_check([date(2016, 3, 1), date(2021, 4, 2)], 60) == date(2026, 4, 2)
    assert next_check([], 60) is None
