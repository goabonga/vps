# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: the releases that the worker wrote in a real PostgreSQL."""

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from vps_api import escales
from vps_api.main import create_app
from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.escales import EscalesFeed

SERVICES = [
    {"image": "docker.io/library/nextcloud", "tag": "34.0.1-apache"},
    {"image": "docker.io/library/postgres", "tag": "latest", "version": "16.3"},
]


@pytest.fixture
def sessions(database_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine({"DATABASE_URL": database_url})
    yield create_sessions(engine)
    engine.dispose()


@pytest.fixture
def client(sessions: sessionmaker[Session]) -> TestClient:
    escales.calls.periods.clear()
    return TestClient(create_app([], sessions))


def test_the_releases_that_the_worker_saw_are_used(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    with sessions.begin() as session:
        feed = EscalesFeed(
            application="nextcloud",
            latest=["34.0.9", "35.0.6", "36.0.0"],
            checked_at=datetime(2027, 3, 1, tzinfo=UTC),
        )
        session.add(feed)

    body: Any = {"services": SERVICES[:1]}
    plan = client.post("/api/escales/plan", json=body).json()
    known = {app["id"]: app for app in client.get("/api/escales/catalogue").json()}

    assert [step["to"] for step in plan["steps"]] == ["34.0.9", "35.0.6"]
    assert plan["services"][0]["unread"] == ["36.0.0"]
    assert known["nextcloud"]["unread"] == ["36.0.0"]
    assert known["nextcloud"]["checked_on"] == "2027-03-01"
