# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of veillée: its routes with a real PostgreSQL."""

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from vps_api.main import create_app
from vps_api.veillee import example, routes, store
from vps_api.veillee.limits import Rate
from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.veillee import (
    VeilleeChoice,
    VeilleeNotice,
    VeilleeReading,
    VeilleeSpace,
)

PROFILE: dict[str, Any] = example.PROFILE.model_dump()


@pytest.fixture
def sessions(database_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine({"DATABASE_URL": database_url})
    yield create_sessions(engine)
    engine.dispose()


@pytest.fixture
def client(sessions: sessionmaker[Session]) -> TestClient:
    return TestClient(create_app([], sessions), base_url="http://api/api/veillee")


@pytest.fixture
def notices(sessions: sessionmaker[Session]) -> None:
    """The invented notices, as if the worker had read them two days ago."""
    now = datetime.now(UTC)
    with sessions.begin() as session:
        session.add(VeilleeReading(id=1, tried_at=now, done_at=now))
        for item in example.notices():
            session.add(
                VeilleeNotice(
                    id=item.id,
                    published=item.published,
                    deadline=item.deadline,
                    title=item.title,
                    buyer=item.buyer,
                    departments=item.departments,
                    content=item.content,
                    corrections=item.corrections,
                    read_at=now - timedelta(days=2),
                )
            )


def open_space(client: TestClient) -> dict[str, str]:
    answer = client.post("/spaces", json=PROFILE)
    assert answer.status_code == 201, answer.text
    return {"Authorization": f"Bearer {answer.json()['key']}"}


def ids(answer: Any, group: str) -> list[str]:
    return [item["id"] for item in answer[group]]


def test_the_example_needs_no_database(client: TestClient) -> None:
    found = client.get("/example")

    assert found.status_code == 200
    assert len(found.json()["answer"]["evening"]) == 3


@pytest.mark.usefixtures("notices")
def test_the_notices_of_the_database_are_sorted_as_the_example(
    client: TestClient,
) -> None:
    found = client.post("/sort", json=PROFILE).json()
    shown = client.get("/example").json()["answer"]

    for group in ("evening", "ask", "near", "others"):
        assert ids(found["answer"], group) == ids(shown, group)
    assert found["reading"]["done_at"]


def test_an_empty_database_says_that_nothing_was_read(client: TestClient) -> None:
    found = client.post("/sort", json=PROFILE).json()

    assert found["reading"] == {"done_at": None, "failing": False}
    assert found["answer"]["evening"] == []


@pytest.mark.usefixtures("notices")
def test_a_closed_notice_is_not_shown(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    with sessions.begin() as session:
        session.execute(
            update(VeilleeNotice)
            .where(VeilleeNotice.id == "00-101")
            .values(closed_by="00-300")
        )

    found = client.post("/sort", json=PROFILE).json()["answer"]

    assert ids(found, "evening") == ["00-102", "00-103"]
    assert found["stages"][0]["count"] == 19


@pytest.mark.usefixtures("notices")
def test_a_space_remembers_the_description_and_the_choices(client: TestClient) -> None:
    key = open_space(client)

    assert (
        client.put(
            "/space/choices/00-101", json={"choice": "go"}, headers=key
        ).status_code
        == 204
    )
    client.put("/space/choices/00-102", json={"choice": "go"}, headers=key)
    client.put("/space/choices/00-102", json={"choice": "no"}, headers=key)
    space = client.get("/space", headers=key).json()
    assert space["choices"] == {"00-101": "go", "00-102": "no"}
    assert space["profile"] == PROFILE

    client.put("/space/choices/00-101", json={"choice": ""}, headers=key)
    client.put("/space", json={**PROFILE, "radius": 60}, headers=key)
    space = client.get("/space", headers=key).json()
    assert space["choices"] == {"00-102": "no"}
    assert space["profile"]["radius"] == 60

    unknown = client.put("/space/choices/00-999", json={"choice": "go"}, headers=key)
    assert unknown.status_code == 404


@pytest.mark.usefixtures("notices")
def test_what_was_read_since_the_last_visit_is_new(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    key = open_space(client)

    def new() -> list[str]:
        answer = client.get("/space", headers=key).json()["answer"]
        return [item["id"] for item in answer["evening"] if item["new"]]

    assert new() == []
    now = datetime.now(UTC)
    with sessions.begin() as session:
        session.execute(
            update(VeilleeSpace).values(
                seen_at=now - timedelta(days=1), new_since=now - timedelta(days=3)
            )
        )
        session.execute(
            update(VeilleeNotice)
            .where(VeilleeNotice.id == "00-103")
            .values(read_at=now - timedelta(hours=1))
        )
    assert new() == ["00-103"]
    # A moment later, it is still the same visit.
    assert new() == ["00-103"]


def test_the_link_is_the_only_key(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    key = open_space(client)
    secret = key["Authorization"].removeprefix("Bearer ")

    for header in ("", "Bearer", "Bearer veillee_x", f"Basic {secret}", f"{secret}"):
        answer = client.get("/space", headers={"Authorization": header})
        assert answer.status_code == 401
        assert answer.json()["detail"]["code"] == "unknown_link"
    with sessions() as session:
        kept = session.scalars(select(VeilleeSpace)).one()
        assert secret.encode() not in kept.key_hash
        assert len(kept.key_hash) == 32


@pytest.mark.usefixtures("notices")
def test_deleting_leaves_nothing(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    key = open_space(client)
    client.put("/space/choices/00-101", json={"choice": "go"}, headers=key)

    assert client.delete("/space", headers=key).status_code == 204

    assert client.get("/space", headers=key).status_code == 401
    with sessions() as session:
        assert session.scalars(select(VeilleeSpace)).all() == []
        assert session.scalars(select(VeilleeChoice)).all() == []


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/understand"),
        ("POST", "/sort"),
        ("POST", "/spaces"),
        ("PUT", "/space"),
        ("PUT", "/space/choices/00-101"),
        ("PUT", "/space/choices/%00"),
        ("PUT", "/space/choices/00-101%0a"),
    ],
)
@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"null",
        b"[[[[",
        b'{"text": "\\ud800"}',
        b'{"text": "\\u0000 plombier \\u0000"}',
        b'{"choice": "\\u0000"}',
        json.dumps({**PROFILE, "refused": ["a\x00b"]}).encode(),
        json.dumps({**PROFILE, "town": "\ud800"}).encode(),
        json.dumps({**PROFILE, "turnover": 1e400}).encode(),
        json.dumps({**PROFILE, "radius": 10**30}).encode(),
        json.dumps({**PROFILE, "refused": ["(((((", "\\\\\\"]}).encode(),
        b"\xff\xfe",
        b"[" * 10_000,
    ],
)
def test_a_hostile_request_is_never_an_error_of_the_server(
    client: TestClient, method: str, path: str, body: bytes
) -> None:
    key = open_space(client)

    answer = client.request(
        method, path, content=body, headers={**key, "Content-Type": "application/json"}
    )

    assert answer.status_code < 500, answer.text


def test_an_error_does_not_repeat_what_was_sent(client: TestClient) -> None:
    answer = client.post("/sort", json={**PROFILE, "postcode": "secret"})

    assert answer.status_code == 422
    assert "secret" not in answer.text


def test_a_request_that_is_too_large_is_refused(client: TestClient) -> None:
    assert client.post("/understand", json={"text": "x" * 20_000}).status_code == 413


def test_too_many_requests_are_refused(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(routes, "SORTS", Rate(2, 600))

    answers = [client.post("/sort", json=PROFILE) for _ in range(3)]

    assert [answer.status_code for answer in answers] == [200, 200, 429]
    assert int(answers[-1].headers["retry-after"]) > 0


def test_the_number_of_spaces_is_limited(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    open_space(client)
    monkeypatch.setattr(store, "MAX_SPACES", 1)

    assert client.post("/spaces", json=PROFILE).status_code == 503


def test_the_answers_are_not_cached(client: TestClient) -> None:
    assert client.get("/trades").headers["cache-control"] == "no-store"


def test_without_the_database_only_the_example_is_left() -> None:
    away = create_sessions(
        create_engine({"DATABASE_URL": "postgresql://vps@127.0.0.1:1/vps"})
    )
    client = TestClient(create_app([], away), base_url="http://api/api/veillee")

    assert client.get("/example").status_code == 200
    answer: httpx.Response = client.post("/sort", json=PROFILE)
    assert answer.status_code == 503
    assert answer.json()["detail"]["code"] == "unavailable"
