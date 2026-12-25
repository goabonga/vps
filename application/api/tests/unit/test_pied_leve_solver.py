# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the solver, against the rules and against every possible plan."""

import random
from collections.abc import Iterator
from dataclasses import replace
from itertools import combinations, product

import pytest

from vps_api.pied_leve.plan import (
    DAY,
    Board,
    Person,
    Plan,
    Rules,
    Shift,
    staff,
    violations,
)
from vps_api.pied_leve.solver import MAX_MORE_PEOPLE, Repair, Search, fill, repairs

HOUR = 60


def shift(name: str, start: int, end: int, needed: int = 1, **more: object) -> Shift:
    """Hours of the first day. The name of its post is the letter that it starts with."""
    values = {"minimum": needed, "skill": "", **more}
    return Shift(name, name[0], start * HOUR, end * HOUR, needed, **values)  # type: ignore[arg-type]


def board(shifts: list[Shift], people: list[Person], **given: str) -> Board:
    """given: the shifts of each person, separated by spaces."""
    return Board(
        {one.id: one for one in shifts},
        {one.id: one for one in people},
        {name: frozenset(names.split()) for name, names in given.items()},
    )


def person(name: str, **more: object) -> Person:
    return Person(name, name, **more)  # type: ignore[arg-type]


ALL_DAY = ((0, DAY),)


def best(one: Board, **options: object) -> Repair:
    return repairs(one, one.deserted, **options)[0]  # type: ignore[arg-type]


def test_somebody_free_takes_the_place() -> None:
    event = board(
        [shift("bar", 14, 18)],
        [person("ana", absences=ALL_DAY), person("bob")],
        ana="bar",
    )

    found = best(event)

    assert found.changed == ("bob",)
    assert found.plan["bob"] == {"bar"}
    assert (found.missing, found.under_minimum, found.proven) == (0, 0, True)


def test_two_people_move_when_nobody_free_has_the_skill() -> None:
    event = board(
        [shift("bar", 14, 18, skill="adult"), shift("car park", 14, 18)],
        [
            person("ana", absences=ALL_DAY),
            person("bob", skills=frozenset({"adult"})),
            person("cleo"),
        ],
        ana="bar",
        bob="car park",
    )
    event = replace(event, given={**event.given, "bob": frozenset({"car park"})})

    found = best(event)

    assert found.changed == ("bob", "cleo")
    assert found.plan["bob"] == {"bar"}
    assert found.plan["cleo"] == {"car park"}
    assert found.proven


def test_a_post_that_can_lose_somebody_lends_them() -> None:
    event = board(
        [shift("bar", 14, 18), shift("door", 14, 18, 2, minimum=1)],
        [person("ana", absences=ALL_DAY), person("bob"), person("cleo")],
        ana="bar",
        bob="door",
        cleo="door",
    )

    found = best(event)

    assert (found.under_minimum, found.missing, len(found.changed)) == (0, 1, 1)
    assert staff(found.plan)["door"] == 1


def test_a_post_at_its_minimum_lends_nobody() -> None:
    event = board(
        [shift("bar", 14, 18), shift("door", 14, 18)],
        [person("ana", absences=ALL_DAY), person("bob")],
        ana="bar",
        bob="door",
    )

    assert repairs(event, event.deserted) == []


def test_friends_move_together_or_not_at_all() -> None:
    friends = [person("bob", circle="bc"), person("cleo", circle="bc")]
    alone = board(
        [shift("bar", 14, 18)],
        [person("ana", absences=ALL_DAY), *friends],
        ana="bar",
    )
    assert repairs(alone, alone.deserted) == []

    absents = [person("ana", absences=ALL_DAY), person("abe", absences=ALL_DAY)]
    both = board([shift("bar", 14, 18, 2)], [*absents, *friends], ana="bar", abe="bar")
    assert best(both).changed == ("bob", "cleo")


def test_a_friend_whose_other_half_is_absent_can_help_alone() -> None:
    event = board(
        [shift("bar", 14, 18)],
        [person("ana", absences=ALL_DAY, circle="ab"), person("bob", circle="ab")],
        ana="bar",
    )

    assert best(event).changed == ("bob",)


def test_what_started_is_not_taken_from_anybody() -> None:
    event = board(
        [shift("bar", 14, 18, skill="adult"), shift("car park", 13, 18)],
        [
            person("ana", absences=((14 * HOUR, DAY),)),
            person("bob", skills=frozenset({"adult"})),
            person("cleo"),
        ],
        ana="bar",
    )
    event = replace(event, given={**event.given, "bob": frozenset({"car park"})})

    assert repairs(event, event.deserted, since=14 * HOUR) == []
    assert len(repairs(event, event.deserted, since=13 * HOUR)) == 1


def test_the_one_who_offered_to_help_comes_first() -> None:
    people = [person("bob"), person("cleo", standby=True)]
    event = board(
        [shift("bar", 14, 18)], [person("ana", absences=ALL_DAY), *people], ana="bar"
    )

    assert best(event).changed == ("cleo",)


def test_another_proposal_needs_nobody_of_the_first_ones() -> None:
    people = [person(name) for name in ("bob", "cleo", "dan", "eve")]
    event = board(
        [shift("bar", 14, 18)], [person("ana", absences=ALL_DAY), *people], ana="bar"
    )

    found = repairs(event, event.deserted, excluded=["bob"])

    told = [name for repair in found for name in repair.changed]
    assert sorted(told) == ["cleo", "dan", "eve"]


def random_board(seed: int, people: int, shifts: int, circles: bool = False) -> Board:
    """An event that respects its rules, but for the ones who do not come."""
    pick = random.Random(seed)  # noqa: S311
    posts = {name: pick.choice(["", "", "adult"]) for name in "ABC"}
    made = []
    for index in range(shifts):
        post = pick.choice("ABC")
        start = pick.choice([8, 10, 12, 14, 18, 22, 32, 36]) * HOUR
        needed = pick.randint(1, 2)
        made.append(
            Shift(
                *(f"s{index}", post, start, start + pick.choice([2, 4, 5]) * HOUR),
                *(needed, pick.randint(0, needed), posts[post]),
            )
        )
    crowd = [
        Person(
            *(f"p{index}", f"p{index}"),
            skills=frozenset(["adult"] if pick.random() < 0.6 else []),
            circle="c" if circles and index in (1, 2) else "",
            wishes=frozenset(pick.sample("ABC", pick.randint(0, 1))),
            refuses=frozenset(pick.sample("ABC", pick.choice([0, 0, 1]))),
            standby=pick.random() < 0.3,
            away=((8 * HOUR, 13 * HOUR),) if pick.random() < 0.2 else (),
        )
        for index in range(people)
    ]
    rules = Rules(day_limit=pick.choice([5, 7, 9]) * HOUR)
    event = Board({s.id: s for s in made}, {p.id: p for p in crowd}, {}, rules)
    event = replace(event, given=fill(event).plan)
    absent = pick.sample(crowd, pick.randint(1, max(1, people // 4)))
    changed = {one.id: replace(one, absences=((0, 3 * DAY),)) for one in absent}
    return replace(event, people={**event.people, **changed})


def every_plan(event: Board, targets: tuple[str, ...]) -> Iterator[Plan]:
    """Every plan that the search may give, found without it."""
    now = staff(event.plan)
    names = list(event.shifts)
    choices = []
    for one in event.people.values():
        base = event.plan[one.id]
        alone = replace(event, people={one.id: replace(one, circle="")})
        some = [
            frozenset(shifts)
            for size in range(len(names) + 1)
            for shifts in combinations(names, size)
        ]
        choices.append(
            [own for own in some if own == base or not violations(alone, {one.id: own})]
        )
    room = sum(event.shifts[one].needed - now.get(one, 0) for one in targets)
    for owned in product(*choices):
        plan = dict(zip(event.people, owned, strict=True))
        if sum(plan[one] != event.plan[one] for one in plan) > room + MAX_MORE_PEOPLE:
            continue
        count = staff(plan)
        for name, shift in event.shifts.items():
            before, after = now.get(name, 0), count.get(name, 0)
            most = shift.needed if name in targets else before
            if not min(before, shift.minimum) <= after <= max(before, most):
                break
        else:
            if not violations(event, plan):
                yield plan


def cost(event: Board, targets: tuple[str, ...], plan: Plan) -> tuple[int, ...]:
    """The criteria of the search, counted by the search itself for the last one only."""
    now, count = staff(event.plan), staff(plan)
    under = missing = 0
    for one in event.shifts.values():
        level = one.needed if one.id in targets else min(one.needed, now.get(one.id, 0))
        missing += max(0, level - count.get(one.id, 0))
        under += max(0, min(level, one.minimum) - count.get(one.id, 0))
    search = Search(event, targets)
    search.plan = {name: set(shifts) for name, shifts in plan.items()}
    changed = [one for one in plan if plan[one] != event.plan[one]]
    points = sum(search.inconvenience(event.people[one]) for one in changed)
    return under, missing, len(changed), points


@pytest.mark.parametrize("seed", range(200))
def test_no_plan_is_better_than_the_one_found(seed: int) -> None:
    event = random_board(seed, people=4, shifts=4, circles=seed % 2 == 0)
    targets = event.deserted

    found = Search(event, targets).run()

    assert found.proven
    costs = [cost(event, targets, plan) for plan in every_plan(event, targets)]
    assert min(costs) == cost(event, targets, found.plan)
    assert min(costs)[:3] == (found.under_minimum, found.missing, len(found.changed))


@pytest.mark.parametrize("seed", range(150))
def test_no_plan_breaks_a_rule(seed: int) -> None:
    """Larger events, where some of the friends are apart and some rules already broken."""
    event = random_board(1000 + seed, people=14, shifts=12, circles=True)
    if seed % 3 == 0:
        messy = {**event.given, "p1": frozenset({"s0", "s1"})}
        event = replace(event, given=messy)
    before, now = violations(event, event.plan), staff(event.plan)

    for repair in repairs(event, event.deserted, budget=9_000):
        after = staff(repair.plan)
        assert violations(event, repair.plan) <= before
        for one in event.shifts.values():
            lowest = min(now.get(one.id, 0), one.minimum)
            assert after.get(one.id, 0) >= lowest
            assert after.get(one.id, 0) <= max(now.get(one.id, 0), one.needed)


def test_the_same_event_gives_the_same_plan() -> None:
    event = random_board(7, people=14, shifts=12)
    backwards = replace(
        event,
        people=dict(reversed(list(event.people.items()))),
        shifts=dict(reversed(list(event.shifts.items()))),
    )

    first, second = (repairs(one, one.deserted) for one in (event, backwards))

    assert first
    assert [one.plan for one in first] == [one.plan for one in second]


def test_an_empty_plan_is_filled() -> None:
    shifts = [
        shift(f"{post}{start}", start, start + 4, 2)
        for post in "ABC"
        for start in (8, 13, 18)
    ]
    people = [
        person(f"p{index}", circle="c" if index < 2 else "") for index in range(10)
    ]
    event = board(shifts, people)

    found = fill(event)

    assert (found.to_fill, found.missing) == (18, 0)
    assert violations(event, found.plan) == set()
