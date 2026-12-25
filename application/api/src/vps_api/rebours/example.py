# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""An invented farm, in the middle of its season: forty baskets a week, from May to November."""

from datetime import date
from typing import Any

from vps_api.rebours.backward import monday, plantings_of
from vps_api.rebours.plan import Plan

# The vegetable, the grams in a basket, the first and the last basket, and what is particular.
PROMISE: tuple[tuple[str, int, str, str, dict[str, Any]], ...] = (
    ("lettuce", 300, "05-10", "10-18", {}),
    ("radish", 200, "05-03", "06-21", {}),
    ("turnip", 500, "05-24", "06-28", {"every": 2}),
    ("chard", 400, "06-07", "08-09", {"every": 2}),
    ("beetroot", 500, "06-14", "11-22", {"every": 2}),
    ("cabbage", 900, "06-21", "11-22", {"every": 3}),
    ("courgette", 500, "07-05", "08-23", {}),
    ("carrot", 500, "07-05", "11-22", {}),
    ("tomato", 700, "07-05", "09-06", {"tunnel": True}),
    ("bean", 400, "07-19", "09-27", {"every": 2}),
    ("onion", 250, "07-26", "11-22", {"every": 2}),
    ("potato", 1000, "08-02", "11-22", {"every": 2}),
    ("squash", 1000, "09-27", "11-22", {"every": 2}),
    ("leek", 500, "09-20", "11-22", {}),
)


def example(today: date) -> Plan:
    """The season that comes, so that the example never looks old."""
    year = today.year + (today.month >= 10)
    lines = [
        {
            **{"id": f"v{rank}", "crop": crop, "portion": portion},
            **{"first": f"{year}-{first}", "last": f"{year}-{last}"},
            **more,
        }
        for rank, (crop, portion, first, last, more) in enumerate(PROMISE, start=1)
    ]
    farm = {
        "name": "Trois Sillons farm",
        "first": f"{year}-05-03",
        "last": f"{year}-11-22",
        **{"baskets": 40, "variety": 5, "beds": 33, "tunnel_beds": 6},
        **{"bed_metres": 30, "bed_centimetres": 80, "margin": 15},
    }
    plan = Plan.model_validate({"farm": farm, "lines": lines, "now": f"{year}-07-05"})

    def planned(crop: str, rank: int) -> dict[str, Any]:
        [line] = [one for one in plan.lines if one.crop == crop]
        planting = plantings_of(line, plan.farm)[0][rank - 1]
        return {"line": line.id, "rank": rank, "planned": monday(planting.plant)}

    # A second sowing of carrots three weeks late, and beans that the slugs ate.
    changes = [
        {"kind": "late", "id": "c1", "weeks": 3, **planned("carrot", 2)},
        {
            **{"kind": "lost", "id": "c2", "week": f"{year}-07-05", "percent": 100},
            **planned("bean", 2),
        },
    ]
    return Plan.model_validate({**plan.model_dump(), "changes": changes})
