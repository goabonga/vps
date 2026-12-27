# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What can still be sown this week for the baskets that will miss something."""

from typing import Any

from vps_api.rebours.backward import (
    grams_of_a_quarter,
    method_of,
    monday,
    next_window,
    quarters_for,
)
from vps_api.rebours.calculation import HELD, Season
from vps_api.rebours.catalog import CROPS
from vps_api.rebours.plan import Line
from vps_api.rebours.season import stays_of

# How many other vegetables are worth a line on the page.
OTHERS = 3


def _missing(season: Season, line: Line, now: int) -> dict[int, float]:
    needs = season.needs[line.id]
    served = season.expected[line.id]
    return {
        week: need - served[week]
        for week, need in needs.items()
        if week >= now and served[week] < HELD * need
    }


def _attempt(
    season: Season, line: Line, missing: dict[int, float], now: int
) -> dict[str, Any] | None:
    """The soonest sowing of a vegetable, and the weeks that it would save."""
    farm = season.plan.farm
    method = method_of(line, farm)
    window = next_window(method, line, farm, now + method.nursery)
    if window is None:
        return None
    plant = max(now + method.nursery, window.first)
    ready = plant + method.growth
    saved = [week for week in missing if ready <= week <= ready + method.reach]
    if not saved:
        return None
    free = min(ready + method.hold - 1, max(saved))
    needs = [round(missing[week]) for week in saved]
    stays = stays_of(season.actual)
    room = season.room_of(line)
    empty = sum(
        all(end < plant or start > free for start, end in stays[quarter])
        for quarter in range(room.first, room.first + room.count)
    )
    return {
        "sow": monday(plant - method.nursery).isoformat(),
        "plant": monday(plant).isoformat(),
        "ready": monday(ready).isoformat(),
        "weeks": [monday(week).isoformat() for week in saved],
        "quarters": quarters_for(needs, grams_of_a_quarter(method, farm), method),
        "empty": empty,
    }


def advice(season: Season, now: int) -> dict[str, Any]:
    """The same vegetables again, or others that are ready soon enough."""
    again = []
    for line in season.plan.lines:
        missing = _missing(season, line, now)
        if missing:
            attempt = _attempt(season, line, missing, now)
            weeks = [monday(week).isoformat() for week in missing]
            again.append({"line": line.id, "missing": weeks, "sowing": attempt})
    return {"again": again, "others": _others(season, now) if again else []}


def _others(season: Season, now: int) -> list[dict[str, Any]]:
    farm = season.plan.farm
    promised = {line.crop for line in season.plan.lines}
    holes = {week for line in season.plan.lines for week in _missing(season, line, now)}
    found = []
    for crop in CROPS.values():
        if crop.id in promised:
            continue
        values = {"id": "x", "crop": crop.id, "portion": crop.portion}
        line = Line.model_validate({**values, "first": farm.first, "last": farm.last})
        needs = {week: float(crop.portion * farm.baskets) for week in sorted(holes)}
        attempt = _attempt(season, line, needs, now)
        if attempt:
            found.append({"crop": crop.id, "portion": crop.portion, **attempt})
    found.sort(key=lambda one: (one["weeks"][0], -len(one["weeks"]), one["crop"]))
    return found[:OTHERS]
