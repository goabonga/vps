# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of décalage: a real api, with a real PostgreSQL."""

import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.decalage import Summary, TempoDay

MONTH = {
    "month": "2026-01",
    "slots": 1488,
    "estimated": 1000,
    "peak": 200_000,
    "off": 100_000,
    "tempo": [100_000, 50_000, 50_000, 25_000, 50_000, 25_000],
}
CONTENT = {
    "version": 1,
    "kva": 6,
    "off_peak": {
        "winter": [{"from": 1320, "to": 360}],
        "summer": [{"from": 660, "to": 1020}, {"from": 120, "to": 240}],
    },
    "before": [MONTH],
    "after": [MONTH],
    "habits": [],
    "prices": {
        "base": None,
        "dual": {"subscription": 190.81, "peak": 0.2142, "off": 0.1589},
        "tempo": None,
    },
    "grid": "2026-08-01",
    "edited": True,
}


@pytest.fixture
def sessions(database_url: str) -> sessionmaker[Session]:
    return create_sessions(create_engine({"DATABASE_URL": database_url}))


@pytest.fixture
def api(database_url: str, free_port: Callable[[], int]) -> Iterator[httpx.Client]:
    """An api for this database: the one of the sources, or of the image API_IMAGE."""
    port = free_port()
    options = ["vps_api.main:app", "--host", "127.0.0.1", "--port", str(port)]
    command = [sys.executable, "-m", "uvicorn", *options]
    if image := os.environ.get("API_IMAGE"):
        command = ["docker", "run", "--rm", "--init", "--network=host", "--read-only"]
        command += ["--cap-drop=ALL", "--env=DATABASE_URL", image, *options]
    process = subprocess.Popen(
        command, env={**os.environ, "DATABASE_URL": database_url}
    )
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=20) as client:
            deadline = time.monotonic() + 20
            while True:
                try:
                    client.get("/api/health").raise_for_status()
                    break
                except httpx.TransportError:
                    assert time.monotonic() < deadline
                    time.sleep(0.1)
            yield client
    finally:
        process.terminate()
        process.wait(timeout=20)


def keep(api: httpx.Client) -> tuple[dict[str, str], dict[str, Any]]:
    response = api.post("/api/decalage/summaries", json=CONTENT)
    assert response.status_code == 201, response.text
    answer = response.json()
    return {"Authorization": f"Bearer {answer['secret']}"}, answer


def test_a_summary_is_kept_read_and_deleted(
    api: httpx.Client, sessions: sessionmaker[Session]
) -> None:
    headers, answer = keep(api)
    today = datetime.now(UTC).date()
    assert date.fromisoformat(answer["expires_on"]) == today + timedelta(days=365)

    response = api.get("/api/decalage/summary", headers=headers)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "content": CONTENT,
        "created_on": today.isoformat(),
        "expires_on": answer["expires_on"],
    }

    with sessions() as session:
        kept = session.scalars(select(Summary)).one()
        written = repr((kept.id, kept.secret_hash, kept.content))
        assert answer["secret"].removeprefix("decalage_") not in written

    assert api.delete("/api/decalage/summary", headers=headers).status_code == 204
    assert api.get("/api/decalage/summary", headers=headers).status_code == 404
    assert api.delete("/api/decalage/summary", headers=headers).status_code == 404
    with sessions() as session:
        assert session.scalars(select(Summary)).all() == []


def test_a_summary_too_old_is_not_read_then_is_deleted(
    api: httpx.Client, sessions: sessionmaker[Session]
) -> None:
    headers, _ = keep(api)
    with sessions.begin() as session:
        session.execute(update(Summary).values(expires_on=datetime.now(UTC).date()))

    assert api.get("/api/decalage/summary", headers=headers).status_code == 404
    other, _ = keep(api)
    with sessions() as session:
        assert len(session.scalars(select(Summary)).all()) == 1
    assert api.get("/api/decalage/summary", headers=other).status_code == 200


def test_the_reference_has_the_days_of_the_worker(
    api: httpx.Client, sessions: sessionmaker[Session]
) -> None:
    before = api.get("/api/decalage/reference").json()["tempo"]
    after = date.fromisoformat(before["last"]) + timedelta(days=1)
    with sessions.begin() as session:
        session.add(TempoDay(day=after, colour="white"))

    tempo = api.get("/api/decalage/reference").json()["tempo"]
    assert tempo["last"] == after.isoformat()
    assert tempo["white"] == [*before["white"], after.isoformat()]
    assert tempo["red"] == before["red"]
