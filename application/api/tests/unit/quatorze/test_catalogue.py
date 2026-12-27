# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the starter list and of its suggestions."""

import pytest

from vps_api.quatorze.allergens import FAMILIES, family
from vps_api.quatorze.catalogue import ENTRIES, dropped, key, suggest


def test_each_name_is_there_once() -> None:
    keys = [key(entry.name) for entry in ENTRIES]

    assert len(keys) == len(set(keys)) > 250


def test_every_allergen_is_suggested_by_something() -> None:
    held = {family(code) for entry in ENTRIES for code in entry.contains}

    assert held == set(FAMILIES)


@pytest.mark.parametrize(
    ("name", "same"),
    [
        ("Hors d'ŒUVRE", "hors d'oeuvres"),
        ("Crème fraîche", "creme fraiche"),
        ("walnut", "Walnuts "),
        ("Anchovies", "anchovy"),
        ("tomatoes", "tomato"),
        ("peaches", "peach"),
        ("cookies", "cookie"),
    ],
)
def test_case_accents_and_plurals_do_not_matter(name: str, same: str) -> None:
    assert key(name) == key(same)


@pytest.mark.parametrize(
    ("name", "contains"),
    [
        ("Butter", ["milk"]),
        ("slightly salted butter", ["milk"]),
        ("Wheat flour T55", ["gluten:wheat"]),
        ("lupin flour", ["lupin"]),
        ("potato with butter", ["milk"]),
        ("salt with hazelnuts", ["nuts:hazelnut"]),
        ("milk chocolate and hazelnuts", ["soybeans", "milk", "nuts:hazelnut"]),
        ("fillet of sea bass", ["fish"]),
        ("soya cream", ["soybeans", "milk"]),
        ("smoked salmon", ["fish"]),
        ("tinned anchovies", ["fish"]),
    ],
)
def test_the_suggestions(name: str, contains: list[str]) -> None:
    assert list(suggest(name).contains) == contains


@pytest.mark.parametrize(
    "name", ["melted cocoa butter", "chestnut purée", "rice milk", "butternut squash"]
)
def test_a_longer_name_is_not_the_one_it_starts_with(name: str) -> None:
    assert suggest(name).contains == ()


def test_an_unknown_name_is_not_called_harmless() -> None:
    found = suggest("zorglub")

    assert found.contains == ()
    assert found.known == ()
    assert found.read_label


def test_only_an_exact_name_needs_no_label() -> None:
    assert not suggest("Eggs").read_label
    assert suggest("powdered eggs").read_label
    assert suggest("stock cube").read_label


def test_what_the_person_leaves_out_is_said() -> None:
    assert dropped("butter", []) == ["milk"]
    assert dropped("butter", ["milk"]) == []
    assert dropped("zorglub", []) == []
