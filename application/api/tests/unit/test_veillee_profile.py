# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of what is understood of a description."""

import pytest
from pydantic import ValidationError

from vps_api.veillee.profile import MAX_TEXT, Profile, understand


def test_a_whole_description_is_understood() -> None:
    found = understand(
        "I am a plumber and heating engineer in Rennes, turnover €400,000. I work up to "
        "45 km away. Qualibat 5112. No new build, nor asbestos."
    )

    assert found.trades == ["plumbing"]
    assert (found.postcode, found.town, found.radius) == ("35000", "Rennes", 45)
    assert found.turnover == 400_000
    assert found.qualifications == ["Qualibat 5112"]
    assert found.refused == ["new build", "asbestos"]
    assert found.said["trades"] == "plumber"


def test_a_description_in_french_is_understood_too() -> None:
    found = understand(
        "Je suis plombier chauffagiste à Rennes, 400 000 € de chiffre d'affaires, je "
        "travaille jusqu'à 45 km. Qualibat 5112. Pas de neuf ni de désamiantage."
    )

    assert found.trades == ["plumbing"]
    assert (found.postcode, found.town, found.radius) == ("35000", "Rennes", 45)
    assert found.turnover == 400_000
    assert found.qualifications == ["Qualibat 5112"]
    assert found.refused == ["neuf", "desamiantage"]
    assert found.said["radius"] == "45 km"
    assert found.said["trades"] == "plombier"


@pytest.mark.parametrize(
    ("text", "trades"),
    [
        ("Joiner and cabinetmaker", ["joinery"]),
        ("roofing, then carpentry", ["roofing", "carpentry"]),
        ("tree surgeon", ["landscaping"]),
        ("bricklayer, no painting", ["masonry"]),
        ("baker", []),
        ("menuisier", ["joinery"]),
        ("couverture zinguerie et charpente", ["roofing", "carpentry"]),
        ("Je fais les espaces verts et l'élagage", ["landscaping"]),
        ("maçon, pas de peinture", ["masonry"]),
        ("boulanger", []),
        ("", []),
    ],
)
def test_the_trades_are_named(text: str, trades: list[str]) -> None:
    assert understand(text).trades == trades


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("turnover €480,000", 480_000),
        ("€1.2m a year", 1_200_000),
        ("jobs of €5,000, 650 thousand euros a year", 650_000),
        ("EUR 85k", 85_000),
        ("a crane of 25 m, 12 people", None),
        ("CA 1,2 million", 1_200_000),
        ("85k€", 85_000),
        ("chantiers de 5 000 €, chiffre de 650 000 euros", 650_000),
        ("300000 euros", 300_000),
        ("rayon 40 km", None),
    ],
)
def test_the_turnover_is_the_largest_amount(text: str, amount: int | None) -> None:
    assert understand(text).turnover == amount


@pytest.mark.parametrize(
    ("text", "postcode"),
    [
        ("electrician in Angers", "49000"),
        ("painter near St Etienne", "42000"),
        ("mason in the 29", "29200"),
        ("électricien 49100", "49100"),
        ("peintre sur st etienne", "42000"),
        ("maçon dans le 29", "29200"),
        ("près de Saint-Denis (974)", "97400"),
        ("couvreur 99999", ""),
        # A town is only one after a word that introduces it.
        ("je suis sens dessus dessous", ""),
    ],
)
def test_the_place_is_found(text: str, postcode: str) -> None:
    assert understand(text).postcode == postcode


def test_a_limit_is_not_a_refusal() -> None:
    found = understand("Roofer near Limoges, no more than 50 km, no asbestos")

    assert (found.radius, found.refused) == (50, ["asbestos"])


def test_the_other_towns_of_the_same_name_are_offered() -> None:
    found = understand("plumber in Saint-Denis")

    assert found.town == "Saint-Denis"
    departments = {town["department"] for town in found.namesakes}
    assert departments & {"93", "974"}


def test_what_is_not_said_is_supposed_without_words() -> None:
    found = understand("plumber in Rennes")

    assert found.radius == 40
    assert set(found.said) == {"trades", "postcode"}


@pytest.mark.parametrize(
    "text",
    [
        "\x00" * 50,
        "pas de " * 200,
        "à " * 700,
        "9 " * 700,
        "ni" * 700,
        "no " * 480,
        "€" * 1400,
    ],
)
def test_a_hostile_description_is_only_not_understood(text: str) -> None:
    assert understand(text[:MAX_TEXT]).trades == []


@pytest.mark.parametrize(
    "change",
    [
        {"trades": []},
        {"trades": ["astronaute"]},
        {"postcode": "99999"},
        {"postcode": "75001\n"},
        {"radius": 201},
        {"turnover": -1},
        {"refused": ["amiante\x00"]},
        {"refused": ["mot"] * 11},
        {"town": "x" * 81},
        {"name": "Dupont"},
    ],
)
def test_a_wrong_profile_is_refused(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Profile.model_validate({"trades": ["plumbing"], "postcode": "35000"} | change)
