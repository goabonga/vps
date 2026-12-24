# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: the saved stacks, in a real PostgreSQL."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session, sessionmaker

from vps_api import escales
from vps_api.main import create_app
from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.escales import EscalesStack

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
    escales.creations.periods.clear()
    return TestClient(create_app([], sessions))


def save(client: TestClient) -> dict[str, str]:
    """Saves the stack, and gives the header that opens it."""
    response = client.post("/api/escales/stacks", json={"services": SERVICES})
    assert response.status_code == 201
    assert response.headers["Cache-Control"] == "no-store"
    return {"Authorization": f"Bearer {response.json()['secret']}"}


def test_a_stack_is_saved_changed_and_deleted(client: TestClient) -> None:
    key = save(client)
    saved = client.get("/api/escales/stack", headers=key)
    assert saved.json()["services"] == [
        {**SERVICES[0], "version": None, "target": None},
        {**SERVICES[1], "target": None},
    ]
    assert saved.json()["done"] == []
    kept_until = date.fromisoformat(saved.json()["kept_until"])
    assert kept_until > date.today() + timedelta(days=170)

    done = ["nextcloud:34>35/backup", "nextcloud:34>35/third-party-apps"]
    changed = client.put(
        "/api/escales/stack", headers=key, json={"services": SERVICES[:1], "done": done}
    )
    assert changed.status_code == 200
    again = client.get("/api/escales/stack", headers=key).json()
    assert again["done"] == done
    assert len(again["services"]) == 1

    assert client.delete("/api/escales/stack", headers=key).status_code == 204
    assert client.get("/api/escales/stack", headers=key).status_code == 404


def test_only_the_hash_of_the_secret_is_in_the_database(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    secret = save(client)["Authorization"].removeprefix("Bearer ")
    with sessions() as session:
        [stack] = session.scalars(select(EscalesStack))
        row = str(session.execute(text("SELECT * FROM escales_stack")).one())

    assert stack.secret_hash == sha256(secret.encode()).digest()
    assert len(secret) == 43
    assert secret not in row


@pytest.mark.parametrize(
    "header", ["", "Bearer ", "Bearer short", f"Bearer {'a' * 43}", "Basic YTpi"]
)
def test_a_wrong_secret_opens_nothing(client: TestClient, header: str) -> None:
    save(client)
    for method in ("GET", "DELETE"):
        response = client.request(
            method, "/api/escales/stack", headers={"Authorization": header}
        )
        assert response.status_code == 404


def test_a_stack_that_is_too_old_is_gone_before_it_is_deleted(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    key = save(client)

    def last_used(days: int) -> None:
        past = datetime.now(UTC) - timedelta(days=days)
        with sessions.begin() as session:
            session.execute(update(EscalesStack).values(used_at=past))

    last_used(179)
    assert client.get("/api/escales/stack", headers=key).status_code == 200
    last_used(181)
    assert client.get("/api/escales/stack", headers=key).status_code == 404


def test_opening_a_stack_keeps_it_longer(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    key = save(client)
    with sessions.begin() as session:
        past = datetime.now(UTC) - timedelta(days=100)
        session.execute(update(EscalesStack).values(used_at=past))

    client.get("/api/escales/stack", headers=key)

    with sessions() as session:
        [stack] = session.scalars(select(EscalesStack))
        assert stack.used_at > datetime.now(UTC) - timedelta(minutes=1)


def test_the_number_of_stacks_is_limited(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(escales, "STACKS", 1)
    save(client)
    response = client.post("/api/escales/stacks", json={"services": SERVICES})

    assert response.status_code == 503


def test_saving_is_limited_more_than_reading(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(escales.creations, "count", 1)
    key = save(client)
    refused = client.post("/api/escales/stacks", json={"services": SERVICES})

    assert refused.status_code == 429
    assert client.get("/api/escales/stack", headers=key).status_code == 200


def test_the_secret_is_not_in_the_logs(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    key = save(client)
    client.get("/api/escales/stack", headers=key)

    assert key["Authorization"].removeprefix("Bearer ") not in caplog.text
