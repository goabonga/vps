# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of what a dish holds. The error that hurts someone is a missing allergen."""

import random
from uuid import UUID, uuid4

import pytest

from vps_api.quatorze.allergens import CODES
from vps_api.quatorze.recipes import Book, CycleError, Ingredient, Recipe, State


def ingredient(name: str, *contains: str, confirmed: bool = True) -> Ingredient:
    return Ingredient(uuid4(), name, contains, confirmed=confirmed)


def recipe(name: str, *parts: Ingredient | Recipe) -> Recipe:
    return Recipe(uuid4(), name, tuple(part.id for part in parts))


BUTTER = ingredient("butter", "milk")
FLOUR = ingredient("flour", "gluten:wheat")
EGG = ingredient("egg", "eggs")
SALT = ingredient("salt")


def test_a_dish_holds_what_its_ingredients_hold() -> None:
    dish = recipe("dough", BUTTER, FLOUR, SALT)

    result = Book([BUTTER, FLOUR, SALT], [dish]).result(dish.id)

    assert result.contains == {"gluten:wheat": ("flour",), "milk": ("butter",)}
    assert result.complete


def test_a_sauce_brings_its_allergens_through_every_level() -> None:
    sauce = recipe("sauce", BUTTER, EGG)
    filling = recipe("filling", sauce, SALT)
    pie = recipe("pie", filling, FLOUR)
    # The dish is read before what it uses.
    book = Book([BUTTER, EGG, FLOUR, SALT], [pie, filling, sauce])

    assert list(book.result(pie.id).contains) == ["gluten:wheat", "eggs", "milk"]
    assert book.result(pie.id).contains["eggs"] == ("egg",)


def test_a_sauce_used_twice_counts_in_both_ways() -> None:
    sauce = recipe("sauce", BUTTER)
    left, right = recipe("left", sauce, EGG), recipe("right", sauce, FLOUR)
    dish = recipe("dish", left, right)

    result = Book([BUTTER, EGG, FLOUR], [dish, left, right, sauce]).result(dish.id)

    assert list(result.contains) == ["gluten:wheat", "eggs", "milk"]


def test_a_part_that_does_not_exist_is_an_error() -> None:
    dish = recipe("dish", BUTTER, EGG)

    with pytest.raises(KeyError):
        Book([BUTTER], [dish]).result(dish.id)


@pytest.mark.parametrize("size", [1, 2, 5, 3000])
def test_a_recipe_that_uses_itself_is_refused(size: int) -> None:
    ids = [uuid4() for _ in range(size)]
    loop = [
        Recipe(id, f"r{n}", (BUTTER.id, ids[(n + 1) % size]))
        for n, id in enumerate(ids)
    ]

    with pytest.raises(CycleError) as error:
        Book([BUTTER], loop).check()

    assert error.value.names[0] == error.value.names[-1]
    assert len(error.value.names) == size + 1


def test_a_loop_is_found_when_the_dish_is_out_of_it() -> None:
    first, second = uuid4(), uuid4()
    dish = Recipe(uuid4(), "dish", (first,))
    loop = [Recipe(first, "a", (second,)), Recipe(second, "b", (first,))]

    with pytest.raises(CycleError, match="a > b > a"):
        Book([], [dish, *loop]).result(dish.id)


def test_an_ingredient_that_is_not_confirmed_makes_the_dish_to_check() -> None:
    soup = ingredient("cube", "celery", confirmed=False)
    base = recipe("base", soup)
    dish = recipe("dish", base, BUTTER)
    book = Book([soup, BUTTER], [dish, base])

    assert book.state(dish.id) is State.TO_CHECK
    assert book.result(dish.id).unconfirmed == ("cube",)
    # What is suggested is shown meanwhile.
    assert "celery" in book.result(dish.id).contains


def test_a_recipe_without_ingredients_is_not_without_allergens() -> None:
    sauce = recipe("sauce")
    dish = recipe("dish", sauce, SALT)
    book = Book([SALT], [dish, sauce])

    assert book.state(dish.id) is State.TO_CHECK
    assert book.result(dish.id).empty == ("sauce",)


def test_to_check_is_said_before_to_review() -> None:
    unknown = ingredient("cube", confirmed=False)
    checked = Recipe(uuid4(), "a", (unknown.id,), to_review=True)
    reviewed = Recipe(uuid4(), "b", (SALT.id,), to_review=True)
    book = Book([unknown, SALT], [checked, reviewed])

    assert book.state(checked.id) is State.TO_CHECK
    assert book.state(reviewed.id) is State.TO_REVIEW


def test_traces_are_apart_and_never_hide_an_ingredient() -> None:
    chocolate = Ingredient(uuid4(), "chocolate", ("soybeans",), ("milk", "nuts"), True)
    base = Recipe(uuid4(), "base", (chocolate.id,), traces=("eggs",))
    dish = Recipe(uuid4(), "dish", (base.id, BUTTER.id), traces=("fish",))

    result = Book([chocolate, BUTTER], [base, dish]).result(dish.id)

    assert list(result.contains) == ["soybeans", "milk"]
    assert result.traces == {
        "eggs": ("base",),
        "fish": ("dish",),
        "nuts": ("chocolate",),
    }


def test_the_users_of_an_ingredient_are_found_through_the_recipes() -> None:
    sauce = recipe("sauce", BUTTER)
    dish, other = recipe("dish", sauce), recipe("other", EGG)
    book = Book([BUTTER, EGG], [dish, sauce, other])

    assert book.users(BUTTER.id) == {sauce.id, dish.id}
    assert book.users(sauce.id) == {dish.id}
    assert book.users(dish.id) == set()


@pytest.mark.parametrize("seed", range(40))
def test_nothing_is_missing_in_random_kitchens(seed: int) -> None:
    """Compared with the simplest way to compute it: follow every path."""
    chance = random.Random(seed)  # noqa: S311 (the same changes at each run)
    ingredients = [
        Ingredient(
            uuid4(),
            f"i{n}",
            tuple(chance.sample(CODES, chance.randint(0, 3))),
            tuple(chance.sample(CODES, chance.randint(0, 2))),
            chance.random() < 0.9,
        )
        for n in range(12)
    ]
    recipes: list[Recipe] = []
    for n in range(14):
        # Only what exists already: no loop.
        choice: list[Ingredient | Recipe] = [*ingredients, *recipes]
        parts = tuple(p.id for p in chance.sample(choice, chance.randint(0, 5)))
        traces = tuple(chance.sample(CODES, chance.randint(0, 1)))
        recipes.append(Recipe(uuid4(), f"r{n}", parts, traces))
    things: list[Ingredient | Recipe] = [*ingredients, *recipes]
    by_id = {thing.id: thing for thing in things}

    def walk(id: UUID) -> list[Ingredient | Recipe]:
        thing = by_id[id]
        below = thing.parts if isinstance(thing, Recipe) else ()
        return [thing, *(found for part in below for found in walk(part))]

    chance.shuffle(recipes)
    book = Book(ingredients, recipes)
    for dish in recipes:
        found = walk(dish.id)
        held = [thing for thing in found if isinstance(thing, Ingredient)]
        contains = {code for i in held for code in i.contains}
        maybe = {code for thing in found for code in thing.traces}
        result = book.result(dish.id)
        assert set(result.contains) == contains
        assert set(result.traces) == maybe - contains
        empty = any(isinstance(t, Recipe) and not t.parts for t in found)
        assert result.complete == (all(i.confirmed for i in held) and not empty)
