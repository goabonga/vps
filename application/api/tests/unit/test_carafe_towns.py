# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""Unit tests: a town is found as people write it."""

import pytest

from vps_api.carafe.towns import every, readable, search


@pytest.mark.parametrize(
    ("query", "code"),
    [
        ("Eu", "76255"),
        ("Y", "80829"),
        ("st étienne", "42218"),
        ("SAINT ETIENNE", "42218"),
        ("le havre", "76351"),
        ("havre", "76351"),
        ("évry-cour", "91228"),
        ("35238", "35238"),
        ("2A004", "2A004"),
    ],
)
def test_the_town_that_is_meant_comes_first(query: str, code: str) -> None:
    count, towns = search(query, 5)

    assert towns[0].code == code
    assert count >= len(towns)


def test_two_towns_of_the_same_name_have_their_department() -> None:
    _, towns = search("Saint-Denis", 4)

    assert {town.name for town in towns} == {"Saint-Denis"}
    assert {town.department for town in towns} >= {"93", "974"}


@pytest.mark.parametrize("query", ["", " ", "%", "zzzz", "\0", "' OR 1=1 --", "🚰"])
def test_a_query_without_a_town_finds_nothing(query: str) -> None:
    assert search(query, 5) == (0, [])


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("HAVRE (LE)", "Le Havre"),
        ("ABERGEMENT-CLEMENCIAT (L')", "L'Abergement-Clemenciat"),
        ("SAINT-JEAN-D'ARVES", "Saint-Jean-d'Arves"),
    ],
)
def test_a_name_is_written_as_people_do(name: str, expected: str) -> None:
    assert readable(name) == expected


def test_the_list_holds_the_whole_country() -> None:
    assert len(every()) > 34_000
