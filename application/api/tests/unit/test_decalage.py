# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of décalage: the prices and the days."""

from collections import Counter
from datetime import date, timedelta

from fastapi.testclient import TestClient

from vps_api.decalage.grid import grid
from vps_api.decalage.tempo import merge, shipped
from vps_api.main import create_app
from vps_bdd.engine import create_engine, create_sessions

# Nothing listens there.
SESSIONS = create_sessions(
    create_engine({"DATABASE_URL": "postgresql://vps@127.0.0.1:1/vps"})
)
client = TestClient(create_app([], SESSIONS))


def test_the_prices_are_the_ones_of_the_regulator() -> None:
    """Read again by hand in the open data of the CRE."""
    powers = {one.kva: one for one in grid().powers}

    assert list(powers) == [3, 6, 9, 12, 15, 18, 24, 30, 36]
    six = powers[6].model_dump()
    assert {name: six[name] for name in ("base", "dual", "tempo")} == {
        "base": {"subscription": 190.81, "kwh": 0.2001},
        "dual": {"subscription": 190.81, "peak": 0.2142, "off": 0.1589},
        "tempo": {
            "subscription": 189.98,
            "kwh": (0.1654, 0.1356, 0.1921, 0.1536, 0.7295, 0.1615),
        },
    }
    assert powers[3].tempo is None
    assert powers[18].base is None


def test_each_season_of_tempo_has_its_count_of_days() -> None:
    """The rule of the option: 22 red days and 43 white days from September to August."""
    days = shipped()

    def season(day: date) -> int:
        return day.year if day.month >= 9 else day.year - 1

    red, white = Counter(map(season, days.red)), Counter(map(season, days.white))
    assert [red[year] for year in (2023, 2024, 2025)] == [22, 22, 22]
    assert [white[year] for year in (2023, 2024, 2025)] == [43, 43, 43]
    assert all(day.weekday() < 5 and day.month in (11, 12, 1, 2, 3) for day in days.red)
    assert all(day.weekday() < 6 for day in days.white)


def test_the_newer_days_follow_the_shipped_ones_without_a_hole() -> None:
    known = shipped()
    after = [known.last + timedelta(days=count) for count in range(1, 5)]

    merged = merge(known, {after[0]: "red", after[1]: "blue", after[3]: "white"})

    assert merged.last == after[1]
    assert merged.red == [*known.red, after[0]]
    assert merged.white == known.white


def test_the_database_corrects_a_shipped_day() -> None:
    known = shipped()

    merged = merge(known, {known.red[0]: "blue", known.white[0]: "red"})

    assert known.red[0] not in merged.red
    assert known.white[0] in merged.red
    assert known.white[0] not in merged.white


def test_the_reference_does_without_the_database() -> None:
    response = client.get("/api/decalage/reference")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=3600"
    answer = response.json()
    assert answer["tempo"]["last"] == shipped().last.isoformat()
    assert answer["grid"]["applies_from"] == "2026-08-01"
