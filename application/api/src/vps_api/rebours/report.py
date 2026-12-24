# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the page shows: the plan as it was made, and the season as it goes."""

from collections import defaultdict
from datetime import date
from typing import Any

from vps_api.rebours.advice import advice
from vps_api.rebours.backward import QUARTERS, monday, week_of
from vps_api.rebours.calculation import HELD, Season, follow
from vps_api.rebours.plan import Plan
from vps_api.rebours.season import Booking


def _day(week: int) -> str:
    return monday(week).isoformat()


def _bed(season: Season, quarter: int) -> str:
    bed = quarter // QUARTERS + 1
    outside = season.plan.farm.beds
    return str(bed) if bed <= outside else f"T{bed - outside}"


def _bookings(season: Season, bookings: list[Booking]) -> list[dict[str, Any]]:
    """The quarters of one bed that share the same fate are one piece."""
    pieces: dict[tuple[Any, ...], dict[str, Any]] = {}
    for one in bookings:
        bed = _bed(season, one.quarter)
        key = (one.planting.key, bed, one.start, one.free, one.state, one.by)
        piece = pieces.setdefault(
            key,
            {
                "planting": one.planting.key,
                "bed": bed,
                "quarters": [],
                "wanted": _day(one.wanted),
                "start": _day(one.start),
                "ready": _day(one.ready),
                # What is lost before its planting never holds a bed.
                "free": _day(one.free) if one.holds_the_bed else None,
                "until": _day(one.until),
                "state": one.state,
                "by": one.by,
            },
        )
        piece["quarters"].append(one.quarter % QUARTERS)
    return list(pieces.values())


def _causes(season: Season) -> dict[tuple[str, int], list[dict[str, Any]]]:
    """Why a vegetable is missing, for each week when it could be."""
    causes: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for line, gaps in season.gaps.items():
        for week, gap in gaps.items():
            causes[line, week].append(
                {"kind": gap.reason, "nearest": _day(gap.nearest)}
            )
    actual: dict[str, list[Booking]] = defaultdict(list)
    for booking in season.actual:
        actual[booking.planting.key].append(booking)
    for planting in season.plantings:
        key = planting.key
        found: list[dict[str, Any]] = []
        if key in season.lost:
            found.append({"kind": "lost", "planting": key})
        if key in season.late:
            found.append({"kind": "late", "planting": key})
        blockers = sorted({one.by for one in actual[key] if one.by})
        found += [{"kind": "bed", "planting": key, "by": by} for by in blockers]
        if any(one.state == "too_late" for one in actual[key]):
            found.append({"kind": "too_late", "planting": key})
        if len(actual[key]) < planting.quarters:
            found.append({"kind": "room", "planting": key})
        for week in planting.covers:
            causes[planting.line, week] += found
    return causes


def _basket(season: Season, week: int, causes: dict[Any, Any]) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    counts = {"planned": 0, "expected": 0}
    for line in season.plan.lines:
        need = season.needs[line.id].get(week)
        if need is None:
            continue
        planned = season.promised[line.id][week]
        expected = season.expected[line.id][week]
        counts["planned"] += planned >= HELD * need
        counts["expected"] += expected >= HELD * need
        missing = expected < HELD * need
        items.append(
            {
                "line": line.id,
                "need": need,
                "planned": round(planned),
                "expected": round(expected),
                "causes": causes.get((line.id, week), []) if missing else [],
            }
        )

    def state(count: int) -> str:
        if count < season.plan.farm.variety:
            return "thin"
        return "full" if count == len(items) else "short"

    return {
        "week": _day(week),
        "items": items,
        "planned": {"count": counts["planned"], "state": state(counts["planned"])},
        "expected": {"count": counts["expected"], "state": state(counts["expected"])},
    }


def _load(season: Season) -> list[dict[str, Any]]:
    """The quarters that the promise asks for each week, whether they exist or not."""
    tunnel = {line.id for line in season.plan.lines if line.tunnel}
    load: dict[int, dict[str, int]] = defaultdict(lambda: {"open": 0, "tunnel": 0})
    for planting in season.plantings:
        if not planting.covers:
            # Sown since: the promise did not ask for it.
            continue
        place = "tunnel" if planting.line in tunnel else "open"
        for week in range(planting.plant, planting.free + 1):
            load[week][place] += planting.quarters
    return [{"week": _day(week), **load[week]} for week in sorted(load)]


def report(plan: Plan, today: date) -> dict[str, Any]:
    season = follow(plan)
    causes = _causes(season)
    now = week_of(plan.now or today)
    first, last = week_of(plan.farm.first), week_of(plan.farm.last)
    return {
        "now": _day(now),
        "baskets": [_basket(season, week, causes) for week in range(first, last + 1)],
        "lines": [
            {
                "id": line.id,
                "method": {
                    name: getattr(method, name)
                    for name in (
                        *("yield_grams", "days", "nursery", "hold", "store"),
                        *("continuous", "start", "end", "sources"),
                    )
                },
            }
            for line in plan.lines
            for method in [season.methods[line.id]]
        ],
        "plantings": [
            {
                "key": one.key,
                "line": one.line,
                "rank": one.rank,
                "sow": _day(one.plant - one.nursery),
                "plant": _day(one.plant),
                "ready": _day(one.ready),
                "free": _day(one.free),
                "until": _day(one.until),
                "latest": _day(one.latest),
                "quarters": one.quarters,
                "first": _day(one.covers[0]) if one.covers else None,
                "last": _day(one.covers[-1]) if one.covers else None,
                "late": season.late.get(one.key, 0),
                "lost": season.lost[one.key].percent if one.key in season.lost else 0,
            }
            for one in season.plantings
        ],
        "planned": _bookings(season, season.planned),
        "actual": _bookings(season, season.actual),
        "load": _load(season),
        "orphans": season.orphans,
        "advice": advice(season, now),
    }
