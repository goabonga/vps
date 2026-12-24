# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The plan of an event, and the rules that it may not break.

Nothing here knows the database nor the solver: the solver is checked against these rules. A
moment is a number of minutes, on the clock of the place of the event.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import cached_property
from typing import Literal

DAY = 24 * 60
# A shift that starts at 2 in the morning belongs to the evening before.
DAY_STARTS_AT = 6 * 60
_ORIGIN = datetime(1970, 1, 1)

Span = tuple[int, int]
# Who works on what: the shifts of each volunteer.
Plan = Mapping[str, frozenset[str]]
Reason = Literal[
    "overlap", "pause", "rest", "hours", "skill", "refused", "away", "friends"
]
# A broken rule: its reason, then what it is about. The same problem has the same value.
Violation = tuple[Reason, tuple[str, ...]]


def minutes(moment: datetime) -> int:
    return int((moment - _ORIGIN).total_seconds()) // 60


def moment(value: int) -> datetime:
    return _ORIGIN + timedelta(minutes=value)


def overlaps(one: Span, other: Span) -> bool:
    return one[0] < other[1] and other[0] < one[1]


@dataclass(frozen=True)
class Shift:
    """Some hours at a post. Under the minimum, the post cannot open."""

    id: str
    post: str
    start: int
    end: int
    needed: int
    minimum: int
    skill: str = ""

    @property
    def span(self) -> Span:
        return self.start, self.end

    @property
    def length(self) -> int:
        return self.end - self.start

    @property
    def day(self) -> int:
        return (self.start - DAY_STARTS_AT) // DAY


@dataclass(frozen=True)
class Person:
    """A volunteer. The ones who share a circle asked to work the same shifts."""

    id: str
    name: str
    skills: frozenset[str] = frozenset()
    circle: str = ""
    wishes: frozenset[str] = frozenset()
    refuses: frozenset[str] = frozenset()
    standby: bool = False
    # Told in advance, when the plan was made.
    away: tuple[Span, ...] = ()
    # Learnt later: what the person had to do is to cover again.
    absences: tuple[Span, ...] = ()

    def is_absent(self, shift: Shift) -> bool:
        return any(overlaps(span, shift.span) for span in self.absences)

    def is_free(self, shift: Shift) -> bool:
        """Neither away nor absent: it does not look at the other shifts."""
        spans = (*self.away, *self.absences)
        return not any(overlaps(span, shift.span) for span in spans)


@dataclass(frozen=True)
class Rules:
    """In minutes: between two shifts of a day, between two days, and of work in a day."""

    pause: int = 30
    rest: int = 9 * 60
    day_limit: int = 8 * 60

    def conflict(self, one: Shift, other: Shift) -> Reason | None:
        """Why nobody can do both."""
        first, second = sorted((one, other), key=lambda shift: shift.span)
        gap = second.start - first.end
        if gap < 0:
            return "overlap"
        if first.day == second.day:
            return "pause" if gap < self.pause else None
        return "rest" if gap < self.rest else None


@dataclass(frozen=True)
class Board:
    """An event: its shifts, its volunteers, its rules, and who was given what."""

    shifts: Mapping[str, Shift]
    people: Mapping[str, Person]
    given: Plan
    rules: Rules = field(default_factory=Rules)

    @cached_property
    def plan(self) -> dict[str, frozenset[str]]:
        """Who really works: the shifts given, without the ones of the absent."""
        return {
            person.id: frozenset(
                shift
                for shift in self.given.get(person.id, frozenset())
                if not person.is_absent(self.shifts[shift])
            )
            for person in self.people.values()
        }

    @cached_property
    def circles(self) -> dict[str, tuple[Person, ...]]:
        """The friends who asked to be together, two at least."""
        circles: dict[str, list[Person]] = {}
        for person in self.people.values():
            if person.circle:
                circles.setdefault(person.circle, []).append(person)
        return {
            circle: tuple(friends)
            for circle, friends in circles.items()
            if len(friends) > 1
        }

    @cached_property
    def deserted(self) -> tuple[str, ...]:
        """The shifts that an absent person leaves with a free place, the first ones first."""
        lost = {
            shift
            for person in self.people.values()
            for shift in self.given.get(person.id, frozenset())
            if person.is_absent(self.shifts[shift])
        }
        working = staff(self.plan)
        short = [
            self.shifts[shift]
            for shift in lost
            if working.get(shift, 0) < self.shifts[shift].needed
        ]
        return tuple(shift.id for shift in sorted(short, key=order))


def order(shift: Shift) -> tuple[int, int, str, str]:
    return shift.start, shift.end, shift.post, shift.id


def staff(plan: Plan) -> dict[str, int]:
    """How many people work on each shift."""
    count: dict[str, int] = {}
    for shifts in plan.values():
        for shift in shifts:
            count[shift] = count.get(shift, 0) + 1
    return count


def day_minutes(shifts: Iterable[Shift], day: int) -> int:
    return sum(shift.length for shift in shifts if shift.day == day)


def violations(board: Board, plan: Plan) -> set[Violation]:
    """Every rule that a plan breaks."""
    found: set[Violation] = set()
    for person in board.people.values():
        shifts = sorted(
            (board.shifts[one] for one in plan.get(person.id, ())), key=order
        )
        for index, shift in enumerate(shifts):
            if shift.skill and shift.skill not in person.skills:
                found.add(("skill", (person.id, shift.id)))
            if shift.post in person.refuses:
                found.add(("refused", (person.id, shift.id)))
            if not person.is_free(shift):
                found.add(("away", (person.id, shift.id)))
            for other in shifts[index + 1 :]:
                if reason := board.rules.conflict(shift, other):
                    found.add((reason, (person.id, shift.id, other.id)))
        for day in {shift.day for shift in shifts}:
            if day_minutes(shifts, day) > board.rules.day_limit:
                found.add(("hours", (person.id, str(day))))
    for circle, friends in board.circles.items():
        together = {shift for one in friends for shift in plan.get(one.id, ())}
        for name in together:
            shift = board.shifts[name]
            if any(
                name not in plan.get(one.id, ()) and one.is_free(shift)
                for one in friends
            ):
                found.add(("friends", (circle, name)))
    return found


def obstacles(board: Board, plan: Plan, person: Person, shift: Shift) -> list[Reason]:
    """Why a person cannot take a shift, just as the plan is. Nothing when they can."""
    own = [board.shifts[one] for one in plan.get(person.id, ())]
    found: list[Reason] = []
    if not person.is_free(shift):
        found.append("away")
    if shift.skill and shift.skill not in person.skills:
        found.append("skill")
    if shift.post in person.refuses:
        found.append("refused")
    reasons = {board.rules.conflict(shift, one) for one in own}
    found += [one for one in ("overlap", "pause", "rest") if one in reasons]
    if day_minutes([*own, shift], shift.day) > board.rules.day_limit:
        found.append("hours")
    friends = board.circles.get(person.circle, ())
    if any(
        one.id != person.id
        and one.is_free(shift)
        and shift.id not in plan.get(one.id, ())
        for one in friends
    ):
        found.append("friends")
    return found
