# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The published sheets of a menu: what they keep, and what the public sees of them.

A sheet never changes once published. The kitchen goes on changing after it, and the public
page must not hide it: it compares each dish with the one of today.
"""

import hashlib
import json
from collections.abc import Iterable
from typing import NotRequired, TypedDict
from uuid import UUID

from vps_api.quatorze.allergens import ordered
from vps_api.quatorze.recipes import Book, State


class Dish(TypedDict):
    """contains and traces give, for each allergen, what brings it."""

    id: str
    section: str
    name: str
    contains: dict[str, list[str]]
    traces: dict[str, list[str]]


class Content(TypedDict):
    """What a sheet keeps."""

    kitchen: str
    menu: str
    event_date: str | None
    dishes: list[Dish]


class PublicDish(TypedDict):
    """checking: the kitchen changed something since the sheet, so ask the staff."""

    section: str
    name: str
    contains: list[str]
    traces: list[str]
    checking: bool


class Change(TypedDict):
    """What a dish gains and loses between two sheets."""

    name: str
    kind: str
    added: NotRequired[list[str]]
    removed: NotRequired[list[str]]


def draw(book: Book, recipe: UUID, section: str) -> Dish:
    """A dish as it is now."""
    result = book.result(recipe)
    return {
        "id": str(recipe),
        "section": section,
        "name": book.recipes[recipe].name,
        "contains": {code: list(names) for code, names in result.contains.items()},
        "traces": {code: list(names) for code, names in result.traces.items()},
    }


def digest(content: Content) -> str:
    """Changes when the content does: what someone approved is what gets published."""
    text = json.dumps(content, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def public_dish(dish: Dish, book: Book) -> PublicDish:
    """A dish of a sheet, with what the kitchen changed since.

    It never holds less than the sheet, nor less than the dish of today: a change can only
    add an allergen until the next sheet.
    """
    contains, traces = set(dish["contains"]), set(dish["traces"])
    checking = True
    recipe = UUID(dish["id"])
    if recipe in book.recipes:
        now = book.result(recipe)
        same = contains == set(now.contains) and traces == set(now.traces)
        checking = not same or book.state(recipe) is not State.READY
        contains |= set(now.contains)
        traces |= set(now.traces)
    return {
        "section": dish["section"],
        "name": dish["name"],
        "contains": ordered(contains),
        "traces": ordered(traces - contains),
        "checking": checking,
    }


def changes(before: Iterable[Dish], after: Iterable[Dish]) -> list[Change]:
    """What a new sheet changes for the clients."""
    old = {dish["id"]: dish for dish in before}
    new = {dish["id"]: dish for dish in after}
    found: list[Change] = []
    for id, dish in new.items():
        if id not in old:
            found.append({"name": dish["name"], "kind": "new"})
            continue
        # A trace that becomes an ingredient is a change too.
        held, was = marks(dish), marks(old[id])
        if held != was:
            found.append(
                {
                    "name": dish["name"],
                    "kind": "changed",
                    "added": sorted(held - was),
                    "removed": sorted(was - held),
                }
            )
    found += [
        {"name": dish["name"], "kind": "gone"}
        for id, dish in old.items()
        if id not in new
    ]
    return found


def marks(dish: Dish) -> set[str]:
    """The allergens of a dish, and its traces as `traces/<code>`."""
    return {*dish["contains"], *(f"traces/{code}" for code in dish["traces"])}
