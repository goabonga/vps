# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the beds and of the season: what one accident does to the baskets."""

from datetime import date
from typing import Any

import pytest

from vps_api.rebours.calculation import TooLarge
from vps_api.rebours.example import example
from vps_api.rebours.plan import Plan
from vps_api.rebours.report import report

TODAY = date(2027, 1, 4)


def line(name: str, crop: str, first: str, last: str, **more: Any) -> dict[str, Any]:
    dates = {"first": f"2027-{first}", "last": f"2027-{last}"}
    return {"id": name, "crop": crop, "portion": 300, **dates, **more}


def change(kind: str, name: str, planned: str, rank: int = 1, **more: Any) -> Any:
    identity = {"kind": kind, "id": f"{kind}{name}{rank}", "line": name, "rank": rank}
    return {**identity, "planned": f"2027-{planned}", **more}


def follow(
    lines: list[Any], changes: Any = (), now: str | None = None, **farm: Any
) -> dict[str, Any]:
    """Beds of 20 m2, 40 baskets, and yields that are taken as they are."""
    values = {
        "first": "2027-05-03",
        "last": "2027-11-22",
        "baskets": 40,
        "beds": 4,
        "bed_metres": 25,
        "margin": 0,
        "variety": 1,
        **farm,
    }
    plan = {"farm": values, "lines": lines, "changes": list(changes), "now": now}
    return report(Plan.model_validate(plan), TODAY)


def weeks(answer: dict[str, Any], state: str = "expected") -> dict[str, str]:
    """The state of the baskets, for the weeks that promise something."""
    return {
        basket["week"][5:]: basket[state]["state"]
        for basket in answer["baskets"]
        if basket["items"]
    }


def causes(answer: dict[str, Any], week: str) -> list[str]:
    [basket] = [one for one in answer["baskets"] if one["week"] == f"2027-{week}"]
    return [cause["kind"] for item in basket["items"] for cause in item["causes"]]


LETTUCE = line("a", "lettuce", "07-05", "07-26")
# 100 kg of early potatoes ask for 5 quarters, from 5 April to 11 July.
POTATO = line("p", "potato", "07-05", "07-05", portion=2500)


def test_a_promise_that_fits_is_kept() -> None:
    answer = follow([LETTUCE])

    assert set(weeks(answer).values()) == {"full"}
    assert [one["key"] for one in answer["plantings"]] == ["a-1", "a-2"]
    assert answer["planned"] == answer["actual"]
    first = answer["actual"][0]
    assert (first["bed"], first["quarters"], first["state"]) == ("1", [0, 1, 2], "ok")


def test_a_late_sowing_empties_its_baskets_and_not_the_others() -> None:
    answer = follow([LETTUCE], [change("late", "a", "05-03", weeks=1)])

    assert set(weeks(answer, "planned").values()) == {"full"}
    assert weeks(answer) == {
        **{"07-05": "thin", "07-12": "full"},
        **{"07-19": "full", "07-26": "full"},
    }
    assert causes(answer, "07-05") == ["late"]


def test_a_lost_crop_gives_nothing_from_that_week() -> None:
    lost = change("lost", "a", "05-03", week="2027-07-12", percent=100)
    answer = follow([LETTUCE], [lost])

    assert weeks(answer)["07-05"] == "full"
    assert weeks(answer)["07-12"] == "thin"
    assert weeks(answer)["07-19"] == "full"
    # Its bed is free from that week.
    assert answer["actual"][0]["free"] == "2027-07-05"


def test_a_part_that_is_lost_is_a_part_that_is_missing() -> None:
    lost = change("lost", "a", "05-03", week="2027-05-31", percent=50)
    answer = follow([LETTUCE], [lost])
    items = {one["week"][5:]: one["items"] for one in answer["baskets"]}

    # 3 quarters are 35.5 kg: half of them serve the first week, and part of the next one.
    assert items["07-05"][0]["expected"] == 12_000
    assert 5_000 < items["07-12"][0]["expected"] < 6_500


def test_a_crop_lost_before_its_planting_never_takes_its_bed() -> None:
    lost = change("lost", "a", "05-03", week="2027-04-19", percent=100)
    first = follow([LETTUCE], [lost])["actual"][0]

    assert (first["state"], first["free"]) == ("lost", None)


def test_what_leaves_late_pushes_what_comes_next() -> None:
    """One bed: the radishes follow the potatoes on it, and wait for them."""
    radish = line("r", "radish", "08-09", "08-09", portion=600)
    lines = [{**POTATO, "portion": 2000}, radish]
    good = follow(lines, beds=1)
    late = follow(lines, [change("late", "p", "04-05", weeks=3)], beds=1)

    assert weeks(good) == {"07-05": "full", "08-09": "full"}
    assert weeks(late) == {"07-05": "thin", "08-09": "thin"}
    assert causes(late, "08-09") == ["bed"]
    [pushed] = [one for one in late["actual"] if one["planting"] == "r-1"]
    assert pushed["by"] == "p-1"
    assert (pushed["wanted"], pushed["start"]) == ("2027-07-12", "2027-08-02")


def test_a_bed_that_is_booked_twice_is_told_and_feeds_nobody_twice() -> None:
    """Potatoes and lettuces want the only bed at the same time."""
    answer = follow([{**POTATO, "portion": 2000}, LETTUCE], beds=1)
    waiting = [one for one in answer["planned"] if one["by"]]

    assert {(one["planting"], one["by"], one["bed"]) for one in waiting} == {
        ("a-1", "p-1", "1"),
        ("a-2", "p-1", "1"),
    }
    assert weeks(answer)["07-05"] == "short"
    assert causes(answer, "07-12") == ["bed"]


def test_who_has_no_room_never_pushes_who_has_some() -> None:
    lines = [{**POTATO, "portion": 2000}, LETTUCE]
    alone = follow(lines[:1], beds=1)["planned"]
    both = follow(lines, beds=1)["planned"]

    assert [one for one in both if one["planting"] == "p-1"] == alone


def test_what_waits_after_its_season_is_not_planted() -> None:
    """Beans that would be sown after 15 August are not: nothing says that they ripen."""
    bean = line("b", "bean", "09-20", "09-20")
    answer = follow([bean], [change("late", "b", "08-02", weeks=3)])

    assert {one["state"] for one in answer["actual"]} == {"too_late"}
    assert "too_late" in causes(answer, "09-20")


def test_a_promise_larger_than_the_farm_is_not_kept() -> None:
    answer = follow([POTATO], beds=1)

    assert weeks(answer) == {"07-05": "thin"}
    assert causes(answer, "07-05") == ["room"]
    assert max(week["open"] for week in answer["load"]) == 5


def test_without_a_tunnel_nothing_grows_in_it() -> None:
    answer = follow([{**LETTUCE, "tunnel": True}])

    assert answer["actual"] == []
    assert set(weeks(answer).values()) == {"thin"}


def test_the_grower_chooses_a_bed() -> None:
    place = change("place", "a", "05-03", bed=3)
    answer = follow([LETTUCE], [place])
    beds = {one["planting"]: one["bed"] for one in answer["planned"]}

    assert beds == {"a-1": "3", "a-2": "1"}


def test_two_plantings_put_on_the_same_bed_are_booked_twice() -> None:
    other = line("b", "lettuce", "07-05", "07-12")
    places = [change("place", name, "05-03", bed=2) for name in "ab"]
    answer = follow([LETTUCE, other], places)

    assert [one["by"] for one in answer["planned"] if one["by"]] == ["a-1"]


def test_a_change_of_another_promise_is_not_applied() -> None:
    """The plan moved since: the accident is shown as an orphan, and changes nothing."""
    late = change("late", "a", "05-10", weeks=3)
    far = change("place", "a", "05-03", bed=9)
    answer = follow([LETTUCE], [late, far])

    assert answer["orphans"] == [late["id"], far["id"]]
    assert answer["planned"] == answer["actual"]


def test_a_basket_is_thin_under_the_variety_that_the_grower_wants() -> None:
    answer = follow([LETTUCE, line("r", "radish", "07-05", "07-05")], variety=2)

    assert weeks(answer) == {
        **{"07-05": "full", "07-12": "thin"},
        **{"07-19": "thin", "07-26": "thin"},
    }


def test_the_week_of_the_grower_is_the_one_of_today() -> None:
    assert follow([])["now"] == "2027-01-04"


def resow(name: str, planned: str, quarters: int) -> dict[str, Any]:
    values = {"kind": "resow", "id": "again", "line": name, "quarters": quarters}
    return {**values, "planned": f"2027-{planned}"}


def test_what_is_lost_may_be_sown_again_in_time() -> None:
    """The radishes of August are lost on 19 July: 27 days are enough to save the last ones."""
    radish = line("r", "radish", "08-09", "08-30")
    lost = [
        change("lost", "r", "07-12", week="2027-07-19", percent=100),
        change("lost", "r", "07-26", rank=2, week="2027-07-19", percent=100),
    ]
    answer = follow([radish], lost, now="2027-07-19")
    [again] = answer["advice"]["again"]

    assert again["missing"] == ["2027-08-09", "2027-08-16", "2027-08-23", "2027-08-30"]
    assert (again["sowing"]["sow"], again["sowing"]["ready"]) == (
        "2027-07-19",
        "2027-08-16",
    )
    assert again["sowing"]["weeks"] == ["2027-08-16", "2027-08-23"]
    # 24 kg, by 6.6 kg for each quarter.
    assert (again["sowing"]["quarters"], again["sowing"]["empty"]) == (4, 16)

    saved = follow([radish], [*lost, resow("r", "07-19", 4)], now="2027-07-19")
    assert weeks(saved) == {
        **{"08-09": "thin", "08-16": "full"},
        **{"08-23": "full", "08-30": "thin"},
    }
    # The plan does not move: only the season does.
    assert saved["planned"] == answer["planned"]
    assert saved["load"] == answer["load"]


def test_a_vegetable_that_comes_too_late_is_said_so() -> None:
    lost = change("lost", "p", "04-05", week="2027-06-28", percent=100)
    [again] = follow([POTATO], [lost], now="2027-06-28")["advice"]["again"]

    assert again["sowing"] is None


def test_others_may_fill_the_hole() -> None:
    lost = change("lost", "a", "05-17", rank=2, week="2027-06-21", percent=100)
    long = line("a", "lettuce", "07-05", "09-06")
    answer = follow([long], [lost], now="2027-06-21")
    others = answer["advice"]["others"]

    assert "radish" in [one["crop"] for one in others]
    assert "lettuce" not in [one["crop"] for one in others]
    assert len(others) <= 3


def test_nothing_is_advised_when_nothing_is_missing() -> None:
    assert follow([LETTUCE])["advice"] == {"again": [], "others": []}


def test_the_past_is_not_advised() -> None:
    lost = change("lost", "a", "05-03", week="2027-07-05", percent=100)
    answer = follow([LETTUCE], [lost], now="2027-07-19")

    assert answer["advice"]["again"] == []


def test_a_sowing_added_in_a_full_farm_waits_as_the_others() -> None:
    lines = [{**POTATO, "portion": 2000}, line("r", "radish", "06-21", "08-30")]
    answer = follow(lines, [resow("r", "05-31", 2)], beds=1)
    [added] = [one for one in answer["actual"] if one["planting"] == "r-s1"]

    assert added["by"] == "p-1"


def test_a_promise_without_measure_is_not_computed() -> None:
    lines = [
        line(f"r{rank}", "radish", "05-03", "11-22", custom={"hold": 1})
        for rank in range(30)
    ]
    with pytest.raises(TooLarge):
        follow(lines, beds=100)


@pytest.mark.parametrize("today", [date(2026, 12, 24), date(2028, 2, 29)])
def test_the_example_shows_everything_that_can_go_wrong(today: date) -> None:
    plan = example(today)
    answer = report(plan, today)

    assert plan.farm.last > today
    assert answer["orphans"] == []
    kinds = {
        cause["kind"]
        for basket in answer["baskets"]
        for item in basket["items"]
        for cause in item["causes"]
    }
    assert {"early", "late", "lost", "bed"} <= kinds
    # Some beds are booked twice in the plan itself.
    assert any(one["by"] for one in answer["planned"])
    assert any(one["sowing"] for one in answer["advice"]["again"])
    assert answer["advice"]["others"]
