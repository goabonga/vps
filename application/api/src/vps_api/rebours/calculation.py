# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Every step for a plan: as it was made, then as the season goes."""

from dataclasses import dataclass, field

from vps_api.rebours.backward import (
    QUARTERS,
    Gap,
    Method,
    Planting,
    added_planting,
    method_of,
    needs_of,
    plantings_of,
    week_of,
)
from vps_api.rebours.plan import Late, Line, Lost, Plan, Resow
from vps_api.rebours.season import (
    Booking,
    Loss,
    Room,
    Seat,
    book,
    harvest,
    place,
    stays_of,
)

# A vegetable is in the basket when it has nearly the promised weight.
HELD = 0.9
# Much more than a farm with the largest number of beds. Beyond, a figure is wrong, and the
# calculation would be long.
MAX_PLANTINGS = 400
MAX_SEATS = 5000


class TooLarge(ValueError):
    """The promise asks for more than what is worth a calculation."""


@dataclass
class Season:
    """Every step of the calculation, for a plan."""

    plan: Plan
    methods: dict[str, Method] = field(default_factory=dict)
    needs: dict[str, dict[int, int]] = field(default_factory=dict)
    gaps: dict[str, dict[int, Gap]] = field(default_factory=dict)
    plantings: list[Planting] = field(default_factory=list)
    late: dict[str, int] = field(default_factory=dict)
    lost: dict[str, Loss] = field(default_factory=dict)
    # The changes that match no planting any more, because the promise changed since.
    orphans: list[str] = field(default_factory=list)
    planned: list[Booking] = field(default_factory=list)
    actual: list[Booking] = field(default_factory=list)
    promised: dict[str, dict[int, float]] = field(default_factory=dict)
    expected: dict[str, dict[int, float]] = field(default_factory=dict)

    def room_of(self, line: Line) -> Room:
        beds = self.plan.farm.beds * QUARTERS
        if line.tunnel:
            return Room(beds, self.plan.farm.tunnel_beds * QUARTERS)
        return Room(0, beds)


def follow(plan: Plan) -> Season:
    season = Season(plan)
    for line in plan.lines:
        plantings, gaps = plantings_of(line, plan.farm)
        season.methods[line.id] = method_of(line, plan.farm)
        season.needs[line.id] = needs_of(line, plan.farm)
        season.gaps[line.id] = {gap.week: gap for gap in gaps}
        season.plantings += plantings
    rooms = {line.id: season.room_of(line) for line in plan.lines}
    seats = sum(min(one.quarters, rooms[one.line].count) for one in season.plantings)
    if len(season.plantings) > MAX_PLANTINGS or seats > MAX_SEATS:
        raise TooLarge
    pins = _read_changes(season, rooms)
    places = place(season.plantings, rooms, pins, {})
    season.planned = book(season.plantings, places, {}, {})
    season.promised = harvest(season.needs, season.planned, {})
    season.actual = book(season.plantings, places, season.late, season.lost)
    _add_resown(season, rooms, places)
    season.expected = harvest(season.needs, season.actual, season.lost)
    return season


def _add_resown(
    season: Season, rooms: dict[str, Room], places: dict[str, list[Seat]]
) -> None:
    """What was sown since goes where the season leaves room, not where the plan did."""
    lines = {line.id: line for line in season.plan.lines}
    added = [
        added_planting(
            lines[one.line], season.plan.farm, week_of(one.planned), one.quarters, rank
        )
        for rank, one in enumerate(
            (one for one in season.plan.changes if isinstance(one, Resow)), start=1
        )
    ]
    if added:
        season.plantings += added
        places |= place(added, rooms, {}, stays_of(season.actual))
        season.actual = book(season.plantings, places, season.late, season.lost)


def _read_changes(season: Season, rooms: dict[str, Room]) -> dict[str, int]:
    """Fills what is late and lost, and gives the beds that the grower chose."""
    pins: dict[str, int] = {}
    known = {(one.line, one.rank): one for one in season.plantings}
    for change in season.plan.changes:
        if isinstance(change, Resow):
            continue
        planting = known.get((change.line, change.rank))
        if planting is None or planting.plant != week_of(change.planned):
            season.orphans.append(change.id)
        elif isinstance(change, Late):
            season.late[planting.key] = change.weeks
        elif isinstance(change, Lost):
            season.lost[planting.key] = Loss(week_of(change.week), change.percent)
        elif change.bed * QUARTERS <= rooms[change.line].count:
            pins[planting.key] = change.bed
        else:
            season.orphans.append(change.id)
    return pins
