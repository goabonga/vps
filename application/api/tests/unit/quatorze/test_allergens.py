# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the list of the allergens."""

import pytest

from vps_api.quatorze.allergens import CODES, FAMILIES, family, missing, ordered


def test_there_are_fourteen_allergens() -> None:
    assert len(FAMILIES) == 14
    assert len(CODES) == len(set(CODES)) == 14 + 4 + 8


def test_the_kinds_are_the_ones_of_the_regulation() -> None:
    kinds = {name: len(kinds) for name, kinds in FAMILIES.items() if kinds}

    assert kinds == {"gluten": 4, "nuts": 8}


def test_codes_are_ordered_once() -> None:
    assert ordered(["milk", "gluten:rye", "milk", "gluten"]) == [
        "gluten",
        "gluten:rye",
        "milk",
    ]


def test_an_unknown_code_is_never_dropped_in_silence() -> None:
    with pytest.raises(ValueError, match="egg"):
        ordered(["milk", "egg"])


def test_a_kind_belongs_to_its_family() -> None:
    assert {family(code) for code in CODES} == set(FAMILIES)


@pytest.mark.parametrize(
    ("declared", "expected", "forgotten"),
    [
        ([], ["milk"], ["milk"]),
        (["milk"], ["milk"], []),
        (["gluten"], ["gluten:wheat"], []),
        (["gluten:rye"], ["gluten:wheat"], ["gluten:wheat"]),
        (["gluten:rye"], ["gluten"], []),
        (["nuts:almond"], ["nuts:almond", "nuts:walnut"], ["nuts:walnut"]),
    ],
)
def test_what_is_missing(
    declared: list[str], expected: list[str], forgotten: list[str]
) -> None:
    assert missing(declared, expected) == forgotten
