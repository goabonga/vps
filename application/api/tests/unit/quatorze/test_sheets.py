# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the sheets: what the public sees after a change."""

from dataclasses import replace
from uuid import uuid4

from vps_api.quatorze.recipes import Book, Ingredient, Recipe
from vps_api.quatorze.sheets import Content, Dish, changes, digest, draw, public_dish

STOCK = Ingredient(uuid4(), "stock", ("celery",), ("milk",), True)
DISH = Recipe(uuid4(), "soup", (STOCK.id,))
SHEET = draw(Book([STOCK], [DISH]), DISH.id, "Starters")


def test_a_dish_that_did_not_change_is_shown_as_published() -> None:
    assert public_dish(SHEET, Book([STOCK], [DISH])) == {
        "section": "Starters",
        "name": "soup",
        "contains": ["celery"],
        "traces": ["milk"],
        "checking": False,
    }


def test_a_new_allergen_is_shown_before_the_next_sheet() -> None:
    book = Book([replace(STOCK, contains=("celery", "fish"))], [DISH])

    shown = public_dish(SHEET, book)

    assert shown["contains"] == ["fish", "celery"]
    assert shown["checking"]


def test_an_allergen_that_goes_stays_until_the_next_sheet() -> None:
    """The dishes that are already cooked still hold it."""
    shown = public_dish(SHEET, Book([replace(STOCK, contains=())], [DISH]))

    assert shown["contains"] == ["celery"]
    assert shown["checking"]


def test_a_trace_that_becomes_an_ingredient_is_no_longer_a_trace() -> None:
    book = Book([replace(STOCK, contains=("celery", "milk"))], [DISH])

    shown = public_dish(SHEET, book)

    assert (shown["contains"], shown["traces"]) == (["milk", "celery"], [])


def test_a_product_that_changed_is_being_checked_even_with_the_same_allergens() -> None:
    unconfirmed = Book([replace(STOCK, confirmed=False)], [DISH])
    to_review = Book([STOCK], [replace(DISH, to_review=True)])

    assert public_dish(SHEET, unconfirmed)["checking"]
    assert public_dish(SHEET, to_review)["checking"]


def test_a_dish_that_was_deleted_keeps_its_allergens() -> None:
    shown = public_dish(SHEET, Book([], []))

    assert shown["contains"] == ["celery"]
    assert shown["checking"]


def test_the_changes_between_two_sheets() -> None:
    more = replace(STOCK, contains=("celery", "milk"), traces=())
    after = draw(Book([more], [DISH]), DISH.id, "Starters")
    gone: Dish = {**SHEET, "id": "gone", "name": "pie"}

    assert changes([SHEET, gone], [after]) == [
        {
            "name": "soup",
            "kind": "changed",
            "added": ["milk"],
            "removed": ["traces/milk"],
        },
        {"name": "pie", "kind": "gone"},
    ]
    assert changes([], [after]) == [{"name": "soup", "kind": "new"}]
    assert changes([after], [after]) == []


def test_the_digest_changes_with_the_sheet() -> None:
    content: Content = {
        "kitchen": "k",
        "menu": "m",
        "event_date": None,
        "dishes": [SHEET],
    }

    assert digest(content) == digest({**content})
    assert digest(content) != digest({**content, "menu": "other"})
