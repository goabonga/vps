# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the backward calculation, checked by hand."""

from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError

from vps_api.rebours.backward import method_of, monday, plantings_of, week_of
from vps_api.rebours.plan import Farm, Line, Plan

# A quarter of bed is 25 m x 0.8 m / 4 = 5 m2, and nothing is taken away from the yields.
FARM: dict[str, Any] = {
    "first": "2027-05-03",
    "last": "2027-11-29",
    "baskets": 40,
    "beds": 20,
    "bed_metres": 25,
    "bed_centimetres": 80,
    "margin": 0,
}


def farm(**changes: Any) -> Farm:
    return Farm.model_validate({**FARM, **changes})


def line(crop: str, first: str, last: str, **more: Any) -> Line:
    values = {"id": "a", "crop": crop, "portion": 300, "first": first, "last": last}
    return Line.model_validate({**values, **more})


def week(day: str) -> int:
    return week_of(date.fromisoformat(day))


def test_the_weeks_are_named_by_their_monday() -> None:
    assert monday(week("2027-01-03")) == date(2026, 12, 28)
    assert monday(week("2027-01-04")) == date(2027, 1, 4)
    assert farm(first="2027-05-06").first == date(2027, 5, 3)


def test_a_basket_gives_the_week_of_its_sowing() -> None:
    """Lettuce: 58 days are 9 weeks in the bed, after 6 weeks as young plants."""
    [planting], gaps = plantings_of(line("lettuce", "2027-07-05", "2027-07-12"), farm())

    assert gaps == []
    assert planting.ready == week("2027-07-05")
    assert planting.plant == week("2027-05-03")
    assert planting.plant - planting.nursery == week("2027-03-22")
    # 2 weeks x 40 baskets x 300 g = 24 kg. A quarter gives 5 m2 x 2.37 kg = 11.85 kg.
    assert planting.quarters == 3
    assert planting.free == week("2027-07-12")


def test_a_long_promise_needs_several_plantings() -> None:
    """A lettuce waits two weeks in its bed: eight weeks are four plantings."""
    plantings, gaps = plantings_of(line("lettuce", "2027-06-07", "2027-07-26"), farm())

    assert gaps == []
    assert [monday(one.ready).isoformat() for one in plantings] == [
        "2027-06-07",
        "2027-06-21",
        "2027-07-05",
        "2027-07-19",
    ]
    assert [one.rank for one in plantings] == [1, 2, 3, 4]


def test_what_gives_every_week_is_counted_on_its_weekly_part() -> None:
    """Courgette: 5 m2 x 3.75 kg = 18.75 kg in 8 weeks, for 12 kg asked each week."""
    [short], _ = plantings_of(line("courgette", "2027-07-26", "2027-08-02"), farm())
    [long], _ = plantings_of(line("courgette", "2027-07-26", "2027-09-13"), farm())

    # 12 kg / (18.75 kg / 8) = 5.1 quarters, for two weeks as for eight.
    assert short.quarters == long.quarters == 6


def test_the_margin_asks_for_more_beds() -> None:
    promise = line("carrot", "2027-08-02", "2027-09-06", portion=1000)
    [bare], _ = plantings_of(promise, farm())
    [careful], _ = plantings_of(promise, farm(margin=50))

    # 240 kg, by 21.3 kg then by 10.65 kg.
    assert (bare.quarters, careful.quarters) == (12, 23)


def test_a_week_before_the_season_is_said_to_be_too_early() -> None:
    """Tomato: planted from the week of 5 May, then 72 days, which are 11 weeks."""
    plantings, gaps = plantings_of(line("tomato", "2027-06-28", "2027-07-26"), farm())

    assert [monday(gap.week).isoformat() for gap in gaps] == [
        "2027-06-28",
        "2027-07-05",
        "2027-07-12",
    ]
    assert {gap.reason for gap in gaps} == {"early"}
    assert {gap.nearest for gap in gaps} == {week("2027-07-19")}
    assert plantings[0].plant == week("2027-05-03")


def test_a_tunnel_gains_weeks() -> None:
    outside, _ = plantings_of(line("tomato", "2027-06-21", "2027-07-26"), farm())
    inside, gaps = plantings_of(
        line("tomato", "2027-06-21", "2027-07-26", tunnel=True), farm()
    )

    assert gaps == []
    assert inside[0].ready == week("2027-06-21") < outside[0].ready


def test_a_week_after_the_season_is_said_to_be_too_late() -> None:
    """Beans planted at the latest on 15 August, 7 weeks, picked for 3 weeks."""
    plantings, gaps = plantings_of(line("bean", "2027-10-04", "2027-11-08"), farm())

    assert plantings[-1].plant == week("2027-08-15")
    assert [gap.reason for gap in gaps] == ["season"] * len(gaps) != []
    assert gaps[0].nearest == plantings[-1].until


def test_what_keeps_serves_the_winter_without_its_bed() -> None:
    [planting], gaps = plantings_of(line("potato", "2027-08-02", "2027-11-29"), farm())

    assert gaps == []
    assert planting.free == planting.ready + 1
    assert planting.covers[-1] == week("2027-11-29")


def test_every_other_week_is_only_planted_for_its_weeks() -> None:
    [planting], _ = plantings_of(
        line("carrot", "2027-08-02", "2027-08-30", every=2), farm()
    )

    assert planting.covers == tuple(week("2027-08-02") + step for step in (0, 2, 4))


def test_a_promise_outside_of_the_season_asks_for_nothing() -> None:
    assert plantings_of(line("carrot", "2028-05-01", "2028-06-05"), farm()) == ([], [])


def test_what_the_grower_knows_replaces_the_assumption() -> None:
    corrected = line(
        "lettuce", "2027-07-05", "2027-07-05", custom={"days": 40, "yield_grams": 3000}
    )
    method = method_of(corrected, farm())
    [planting], _ = plantings_of(corrected, farm())

    assert planting.growth == 6
    assert method.sources["days"] == method.sources["yield_grams"] == "grower"
    assert method.sources["nursery"] == "bulletin"


def test_what_gives_every_week_is_never_stored() -> None:
    kept = line("bean", "2027-08-02", "2027-08-30", custom={"store": 20})

    assert method_of(kept, farm()).store == 0


def test_a_window_may_go_over_the_new_year() -> None:
    garlic = line(
        *("onion", "2027-07-05", "2027-07-05"),
        custom={"start": "10-15", "end": "01-15", "days": 210},
    )
    [planting], _ = plantings_of(garlic, farm())

    assert planting.plant == week("2026-12-07")


@pytest.mark.parametrize(
    "wrong",
    [
        {"baskets": 0},
        {"last": "2027-04-01"},
        {"last": "2028-11-01"},
        {"first": "1999-05-01"},
        {"margin": 90},
        {"last_frost": "01-01"},
        {"name": "a\u202eb"},
        {"unknown": 1},
    ],
)
def test_a_farm_is_bounded(wrong: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        farm(**wrong)


@pytest.mark.parametrize("day", ["02-30", "02-29", "13-01", "1-1", "٠٢-٠١"])
def test_a_day_exists_every_year(day: str) -> None:
    with pytest.raises(ValidationError):
        line("carrot", "2027-08-02", "2027-08-30", custom={"start": day})


def test_a_plan_is_coherent() -> None:
    promise = line("carrot", "2027-08-02", "2027-08-30").model_dump()
    late = {"kind": "late", "id": "x", "rank": 1, "planned": "2027-05-03", "weeks": 2}

    Plan.model_validate({"farm": FARM, "lines": [promise], "changes": []})
    for wrong in (
        {"lines": [promise, promise]},
        {"lines": [promise], "changes": [{**late, "line": "b"}]},
        {"lines": [{**promise, "crop": "ortolan"}]},
    ):
        with pytest.raises(ValidationError):
            Plan.model_validate({"farm": FARM, **wrong})
