# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the trades, with titles of the shape of the real ones, and of the places."""

import pytest

from vps_api.veillee.places import departments_within, find, kilometres, spots
from vps_api.veillee.trades import TRADES, coded, trades_of


@pytest.mark.parametrize(
    ("title", "trades"),
    [
        ("CVC / Plomberie", {"plumbing"}),
        ("Gros ?uvre", {"masonry"}),
        ("Plâtrerie - Peinture", {"plastering", "painting"}),
        ("Charpente métallique", {"metalwork"}),
        ("CHARPENTE COUVERTURE", {"carpentry", "roofing"}),
        ("V.R.D", {"earthworks"}),
        ("Revêtements de sols souples", {"flooring"}),
        ("Isolation thermique par l'extérieur", {"facade"}),
        ("Nettoyage des sanitaires publics", {"cleaning"}),
        ("Nettoyage des installations photovoltaïques", {"cleaning"}),
        ("Diagnostic sanitaire du patrimoine arboré", set()),
        ("Secteur Portes de Millevaches", set()),
        ("Portes automatiques", {"joinery"}),
        ("Ascenseur", set()),
    ],
)
def test_the_title_names_the_trades(title: str, trades: set[str]) -> None:
    assert set(trades_of(title, "", [])) == trades


def test_the_title_wins_over_the_code() -> None:
    """Many buyers give the code of the first lot to every lot."""
    found = trades_of("Électricité", "plomberie", ["45330000"])

    assert {slug: match.by for slug, match in found.items()} == {"electricity": "title"}


def test_the_code_speaks_when_the_title_does_not() -> None:
    found = trades_of("Lot 7", "", ["45331000"])

    assert found["plumbing"].by == "code"
    assert found["plumbing"].evidence == "45331000"


def test_the_code_of_a_lift_is_not_the_one_of_an_electrician() -> None:
    assert coded(["45313100"]) == {}
    assert set(coded(["45311000"])) == {"electricity"}


def test_the_trades_are_all_different() -> None:
    assert len({trade.slug for trade in TRADES}) == len(TRADES)


def test_distances_are_as_the_crow_flies() -> None:
    assert 300 <= kilometres(spots()["35000"], spots()["75001"]) <= 315
    assert kilometres(spots()["35000"], spots()["35000"]) == 0


def test_a_code_for_mail_is_found_by_its_town() -> None:
    """63003 only exists for the letters of Clermont-Ferrand."""
    spot = find("63003", "63003, Clermont-Ferrand Cedex 1", ["63"])

    assert spot and spot.postcode == "63000"


def test_a_town_is_only_looked_for_in_the_departments_of_the_notice() -> None:
    assert find(None, "Ville de Pontivy", ["35"]) is None
    spot = find(None, "Ville de Pontivy", ["56"])
    assert spot and spot.postcode == "56300"
    assert find(None, "", ["56"]) is None


def test_the_departments_of_a_circle() -> None:
    around = departments_within(spots()["35000"], 60)

    assert "35" in around
    assert "13" not in around
