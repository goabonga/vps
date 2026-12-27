# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Until when a guarantee, a contract or a check holds. Nothing here reads a clock.

The durations of the guarantees start at the reception of the works: one, two and ten years
(https://www.service-public.gouv.fr/particuliers/vosdroits/F2958). Whether a given damage is
covered is not a matter of dates only: this tells where to look, not who is right.
"""

from calendar import monthrange
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

GUARANTEE_YEARS = {"completion": 1, "equipment": 2, "ten_year": 10}


def add_months(day: date, months: int) -> date:
    """The same day some months later, or the last one of a shorter month."""
    count = day.year * 12 + day.month - 1 + months
    year, month = count // 12, count % 12 + 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


def guarantee_end(received_on: date, guarantee: str) -> date:
    """The anniversary of the reception: a claim must be made before this day."""
    return add_months(received_on, 12 * GUARANTEE_YEARS[guarantee])


def guarantee_runs(received_on: date, guarantee: str, on: date) -> bool:
    """The day of the anniversary is not counted: better a day too careful than one too late."""
    return received_on <= on < guarantee_end(received_on, guarantee)


@dataclass(frozen=True)
class Term:
    """The current period of a contract."""

    # Its last day, nothing when the contract has no known end.
    ends_on: date | None
    # The last day to tell that it must not be renewed, when it renews itself.
    leave_by: date | None
    runs: bool


def term(
    starts_on: date, ends_on: date | None, renewal: int, notice: int, on: date
) -> Term:
    """The period that holds on a day: a contract that renews itself moves its end.

    Each end is counted from the first one, so that a 31st does not become a 28th for good.
    """
    if ends_on is None:
        return Term(None, None, starts_on <= on)
    end = ends_on
    if renewal and end < on:
        behind = (on.year - ends_on.year) * 12 + on.month - ends_on.month
        periods = max(behind // renewal, 1)
        end = add_months(ends_on, periods * renewal)
        if end < on:
            end = add_months(ends_on, (periods + 1) * renewal)
    leave_by = add_months(end, -notice) if renewal else None
    return Term(end, leave_by, starts_on <= on <= end)


def next_check(done_on: Iterable[date], every: int) -> date | None:
    """When a check is due again, nothing when it was never done."""
    last = max(done_on, default=None)
    return add_months(last, every) if last else None
