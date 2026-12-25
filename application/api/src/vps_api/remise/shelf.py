# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What is free, and why the rest is not.

The view remise_taken says what is taken, with the rules of the late loans. This module only
counts it day by day, to show it: PostgreSQL alone decides if a promise is kept.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

TAKEN = text("""
SELECT taken.item_id, taken.quantity, taken.first_day,
    NULLIF(taken.last_day, 'infinity') AS last_day,
    taken.loan_id, loan.borrower, hold.reason,
    loan.went_at IS NOT NULL AS went, loan.last_day AS due
FROM remise_taken AS taken
JOIN remise_item AS item ON item.id = taken.item_id
LEFT JOIN remise_loan AS loan ON loan.id = taken.loan_id
LEFT JOIN remise_hold AS hold ON hold.id = taken.hold_id
WHERE item.shed_id = :shed
ORDER BY taken.first_day, taken.quantity DESC
""")


@dataclass(frozen=True)
class Taken:
    """Some of an item that is not on the shelf. Without a last day, nobody knows the end."""

    item_id: UUID
    quantity: int
    first_day: date
    last_day: date | None
    loan_id: UUID | None
    borrower: str | None
    # Of a hold: dirty, broken or missing.
    reason: str | None
    went: bool
    due: date | None

    @property
    def kind(self) -> str:
        if self.reason:
            return self.reason
        if not self.went:
            return "promised"
        return "out" if self.last_day else "late"

    @property
    def end(self) -> date | None:
        """The last day as it was agreed: the one of a late loan is over."""
        return self.due if self.kind == "late" else self.last_day

    def covers(self, day: date) -> bool:
        return self.first_day <= day and (self.last_day is None or day <= self.last_day)


def read_taken(session: Session, shed: UUID) -> dict[UUID, list[Taken]]:
    found: dict[UUID, list[Taken]] = defaultdict(list)
    for row in session.execute(TAKEN, {"shed": shed}):
        found[row.item_id].append(Taken(**row._mapping))
    return found


def total(taken: Iterable[Taken], day: date) -> int:
    return sum(one.quantity for one in taken if one.covers(day))


def free_days(stock: int, taken: Sequence[Taken], first: date, last: date) -> list[int]:
    """What is left on each day. Below zero, more was promised than there is."""
    days = range((last - first).days + 1)
    return [stock - total(taken, first + timedelta(number)) for number in days]


def why(taken: Sequence[Taken], first: date, last: date) -> list[dict[str, Any]]:
    """What takes some of the item during these days."""
    return [
        {
            "kind": one.kind,
            "quantity": one.quantity,
            "loan_id": str(one.loan_id) if one.loan_id and not one.reason else None,
            "borrower": one.borrower,
            "first_day": one.first_day.isoformat(),
            "last_day": one.end.isoformat() if one.end else None,
        }
        for one in taken
        if one.first_day <= last and (one.last_day is None or one.last_day >= first)
    ]


def shortage(stock: int, taken: Sequence[Taken], today: date) -> dict[str, Any] | None:
    """The first day when a promise cannot be kept any more, and how many are missing then."""
    changes: Counter[date] = Counter()
    for one in taken:
        if one.last_day and one.last_day < today:
            continue
        changes[max(one.first_day, today)] += one.quantity
        if one.last_day:
            changes[one.last_day + timedelta(days=1)] -= one.quantity
    short: dict[date, list[UUID]] = {}
    count = worst = 0
    for day in sorted(changes):
        count += changes[day]
        if count <= stock:
            continue
        promised = [
            one.loan_id
            for one in taken
            if one.kind == "promised" and one.loan_id and one.covers(day)
        ]
        if promised:
            short[day] = promised
            worst = max(worst, count)
    if not short:
        return None
    return {
        "first_day": min(short).isoformat(),
        "count": worst - stock,
        "loans": [str(loan) for loan in dict.fromkeys(sum(short.values(), []))],
    }
