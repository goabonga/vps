# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of décalage: the prices, the days, the limits and what a summary may hold."""

import copy
from collections import Counter
from datetime import date, timedelta
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from vps_api.decalage.grid import grid
from vps_api.decalage.protection import (
    MAX_BODY,
    PREFIX,
    Limiter,
    bearer,
    hash_of,
    new_secret,
)
from vps_api.decalage.summary import SummaryContent
from vps_api.decalage.tempo import merge, shipped
from vps_api.main import create_app
from vps_bdd.engine import create_engine, create_sessions

# Nothing listens there.
SESSIONS = create_sessions(
    create_engine({"DATABASE_URL": "postgresql://vps@127.0.0.1:1/vps"})
)
client = TestClient(create_app([], SESSIONS))

MONTH = {
    "month": "2026-01",
    "slots": 1488,
    "estimated": 0,
    "peak": 200_000,
    "off": 100_000,
    "tempo": [100_000, 50_000, 50_000, 25_000, 50_000, 25_000],
}
CONTENT: dict[str, Any] = {
    "version": 1,
    "kva": 6,
    "off_peak": {
        "winter": [{"from": 1320, "to": 360}],
        "summer": [{"from": 1320, "to": 360}],
    },
    "before": [MONTH],
    "after": [{**MONTH, "peak": 190_000, "off": 110_000}],
    "habits": [
        {
            "kind": "washing",
            "kwh": 1.2,
            "minutes": 90,
            "from": 1140,
            "to": 1320,
            "per_week": 4,
            "found": 17,
            "looked": 31,
        }
    ],
    "prices": {
        "base": {"subscription": 190.81, "kwh": 0.2001},
        "dual": {"subscription": 190.81, "peak": 0.2142, "off": 0.1589},
        "tempo": {
            "subscription": 189.98,
            "kwh": [0.1654, 0.1356, 0.1921, 0.1536, 0.7295, 0.1615],
        },
    },
    "grid": "2026-08-01",
    "edited": False,
}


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


def test_a_secret_has_256_bits_and_is_not_what_is_kept() -> None:
    secret = new_secret()

    assert len(secret) == len(PREFIX) + 43
    assert secret != new_secret()
    assert bearer(f"Bearer {secret}") == hash_of(secret)
    assert secret.encode() not in hash_of(secret)


@pytest.mark.parametrize(
    "header",
    [
        None,
        "",
        "Bearer",
        "Bearer x",
        f"Basic {new_secret()}",
        f"Bearer {new_secret()}x",
    ],
)
def test_another_secret_opens_nothing(header: str | None) -> None:
    assert bearer(header) is None
    headers = {"Authorization": header} if header else {}
    for method in ("GET", "DELETE"):
        response = client.request(method, "/api/decalage/summary", headers=headers)
        assert response.status_code == 404


def test_the_limiter_lets_go_again_after_a_while() -> None:
    now = 0.0
    limiter = Limiter(count=2, seconds=60, clock=lambda: now)
    limiter.hit()
    now = 30
    limiter.hit()
    with pytest.raises(HTTPException) as refused:
        limiter.hit()
    assert refused.value.status_code == 429
    assert refused.value.headers == {"Retry-After": "31"}
    now = 60
    limiter.hit()


def test_the_example_is_accepted_as_it_is() -> None:
    kept = SummaryContent.model_validate(CONTENT).model_dump(mode="json", by_alias=True)

    assert kept == CONTENT


def change(path: str, value: Any) -> dict[str, Any]:
    changed = copy.deepcopy(CONTENT)
    *parents, last = path.split(".")
    target: Any = changed
    for name in parents:
        target = target[int(name) if name.isdigit() else name]
    target[int(last) if last.isdigit() else last] = value
    return changed


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("version", 2),
        ("kva", 7),
        ("curve", [1, 2, 3]),
        ("before.0.days", {"2026-01-12": 3}),
        ("before.0.month", "2026-13"),
        ("before.0.month", "2026-01\n"),
        ("before.0.peak", 200_201),
        ("before.0.peak", -1),
        ("before.0.peak", 10**400),
        ("before.0.slots", 1491),
        ("before.0.estimated", 400_000),
        ("before", []),
        ("before", [MONTH, MONTH]),
        ("after.0.month", "2026-02"),
        ("after.0", {**MONTH, "peak": 0, "off": 0, "tempo": [0] * 6}),
        ("habits.0.kind", "four"),
        ("habits.0.minutes", 45),
        ("habits", [CONTENT["habits"][0]] * 7),
        ("prices.base.kwh", float("nan")),
        ("prices.dual.peak", 6),
        ("off_peak.winter", [{"from": 0, "to": 1}] * 7),
        ("grid", "yesterday"),
    ],
)
def test_a_summary_holds_nothing_else(path: str, value: Any) -> None:
    with pytest.raises(ValidationError):
        SummaryContent.model_validate(change(path, value))


@pytest.mark.parametrize(
    ("body", "status"),
    [
        (b"", 422),
        (b"{", 422),
        (b"null", 422),
        (b"\xff\xfe", 422),
        (b'{"version": 1' + b"0" * 5000 + b"}", 400),
        (b'{"\\ud800": 1, "caf\xc3\xa9": 1}', 422),
        (b"[" * 30_000, 400),
        (b" " * (MAX_BODY + 1), 413),
    ],
    ids=["empty", "cut", "null", "bytes", "huge", "surrogate", "deep", "large"],
)
def test_a_hostile_request_is_refused_and_not_repeated(
    body: bytes, status: int
) -> None:
    response = client.post(
        "/api/decalage/summaries",
        content=body,
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == status, response.text
    assert "input" not in response.text


def test_a_summary_needs_the_database() -> None:
    response = client.post("/api/decalage/summaries", json=CONTENT)

    assert response.status_code == 503
    assert response.headers["retry-after"] == "10"
