# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""Functional tests of carafe: the routes, a real PostgreSQL, and a double of the service."""

import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from vps_api.carafe import copies
from vps_api.main import create_app
from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.carafe import CarafeCopy

NETWORK = "035000001"
TOWN = "/api/carafe/towns/35238"
SHEET = f"{TOWN}/networks/{NETWORK}"

Open = Callable[..., TestClient]


@pytest.fixture
def sessions(database_url: str) -> sessionmaker[Session]:
    return create_sessions(create_engine({"DATABASE_URL": database_url}))


@pytest.fixture
def open_api(sessions: sessionmaker[Session]) -> Iterator[Open]:
    """Makes an api that asks a double, or nobody."""
    opened = []

    def make(source: Any = None) -> TestClient:
        app = create_app([], sessions, source and source.open)
        client = TestClient(app).__enter__()
        opened.append(client)
        return client

    yield make
    for client in opened:
        client.__exit__(None, None, None)


@pytest.fixture
def rennes(source: Any) -> Any:
    source.link("35238", NETWORK, f"{datetime.now().year}", "-")
    source.add("2026-06-01", "NO3", "70")
    return source


def settled(client: TestClient, path: str) -> dict[str, Any]:
    """The answer once nothing is pending."""
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        response = client.get(path)
        assert response.status_code == 200, response.text
        answer: dict[str, Any] = response.json()
        if answer["state"] != "pending":
            return answer
        time.sleep(0.05)
    raise AssertionError(f"{path} is still pending")


def age(sessions: sessionmaker[Session], **values: Any) -> None:
    with sessions.begin() as session:
        session.execute(update(CarafeCopy).values(**values))


def test_a_town_is_asked_once_for_everybody(open_api: Open, rennes: Any) -> None:
    client = open_api(rennes)

    first = client.get(TOWN).json()
    assert (first["state"], first["networks"]) == ("pending", None)
    town = settled(client, TOWN)
    assert (town["name"], town["department"]) == ("Rennes", "35")
    # "-" is the whole town.
    assert town["networks"] == [{"code": NETWORK, "name": "BOURG", "districts": []}]
    sheet = settled(client, SHEET)["sheet"]
    assert sheet["substances"][0]["episodes"][0]["worst"] == "70"

    asked = len(rennes.asked)
    assert settled(open_api(rennes), SHEET)["sheet"] == sheet
    assert len(rennes.asked) == asked


def test_the_last_copy_stays_when_the_service_is_away(
    open_api: Open, rennes: Any, sessions: sessionmaker[Session]
) -> None:
    client = open_api(rennes)
    settled(client, TOWN)
    sheet = settled(client, SHEET)["sheet"]
    age(sessions, fetched_at=datetime.now(UTC) - copies.FRESH)
    rennes.away = True

    settled(client, SHEET)
    answer = settled(client, SHEET)
    assert (answer["state"], answer["sheet"]) == ("failed", sheet)
    # It is not asked again at once.
    asked = len(rennes.asked)
    assert client.get(SHEET).json()["state"] == "failed"
    assert len(rennes.asked) == asked


def test_a_question_that_stopped_is_asked_again(
    open_api: Open, rennes: Any, sessions: sessionmaker[Session]
) -> None:
    client = open_api(rennes)
    settled(client, TOWN)
    age(sessions, state="pending", moved_at=datetime.now(UTC) - copies.STUCK)

    assert settled(client, TOWN)["state"] == "ready"
    assert len(rennes.asked) == 2


def test_a_copy_made_by_an_older_code_is_made_again(
    open_api: Open, rennes: Any, sessions: sessionmaker[Session]
) -> None:
    client = open_api(rennes)
    settled(client, TOWN)
    settled(client, SHEET)
    with sessions.begin() as session:
        row = session.get_one(CarafeCopy, f"network:{NETWORK}")
        row.reading, row.body = 0, {"old": "form"}

    assert client.get(SHEET).json()["sheet"] is None
    assert settled(client, SHEET)["sheet"]["code"] == NETWORK


def test_a_network_without_results_says_so(open_api: Open, source: Any) -> None:
    source.link("35238", NETWORK, f"{datetime.now().year}", "-")
    client = open_api(source)
    settled(client, TOWN)

    answer = settled(client, SHEET)
    assert (answer["state"], answer["sheet"]) == ("ready", None)


def test_nothing_is_asked_without_the_setting(open_api: Open) -> None:
    client = open_api()

    answer = client.get(TOWN).json()
    assert (answer["state"], answer["networks"]) == ("off", None)
    assert client.get(SHEET).json()["state"] == "off"


def test_the_questions_of_an_hour_are_limited(
    open_api: Open, rennes: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(copies, "HOURLY", 1)
    client = open_api(rennes)

    settled(client, TOWN)
    assert client.get("/api/carafe/towns/28085").json()["state"] == "busy"
    # What is already known is still read.
    assert client.get(TOWN).json()["state"] == "ready"


def test_what_nobody_reads_is_deleted(
    open_api: Open, rennes: Any, sessions: sessionmaker[Session]
) -> None:
    client = open_api(rennes)
    settled(client, TOWN)
    long_ago = datetime.now(UTC).date() - copies.UNREAD - timedelta(days=1)
    age(sessions, used_on=long_ago)

    settled(client, "/api/carafe/towns/28085")
    client.app.state.copies.workers.shutdown()  # type: ignore[attr-defined]
    with sessions() as session:
        assert session.scalars(select(CarafeCopy.key)).all() == ["town:28085"]


def test_the_number_of_copies_is_limited(
    open_api: Open,
    rennes: Any,
    sessions: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(copies, "KEPT", 2)
    client = open_api(rennes)
    for town in ("35238", "28085", "75056"):
        settled(client, f"/api/carafe/towns/{town}")

    client.app.state.copies.workers.shutdown()  # type: ignore[attr-defined]
    with sessions() as session:
        assert set(session.scalars(select(CarafeCopy.key))) == {
            "town:28085",
            "town:75056",
        }


def test_only_a_network_of_the_town_is_asked(open_api: Open, rennes: Any) -> None:
    client = open_api(rennes)
    settled(client, TOWN)
    asked = len(rennes.asked)

    assert client.get(f"{TOWN}/networks/035999999").status_code == 404
    assert len(rennes.asked) == asked


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("/towns", 422),
        ("/towns?q=", 422),
        (f"/towns?q={'a' * 81}", 422),
        ("/towns?q=%00", 200),
        ("/towns?q=%ED%A0%80", 200),
        ("/towns/99999", 404),
        ("/towns/35238'", 422),
        ("/towns/%00", 422),
        ("/towns/35238%0A", 422),
        ("/towns/example/networks/035000001", 404),
        ("/towns/35238/networks/..%2F..%2F", 404),
        ("/towns/35238/networks/abc", 422),
    ],
)
def test_a_strange_request_is_refused(open_api: Open, path: str, status: int) -> None:
    assert open_api().get(f"/api/carafe{path}").status_code == status


def test_towns_are_found_without_the_service(open_api: Open) -> None:
    answer = open_api().get("/api/carafe/towns", params={"q": "chartres"}).json()

    assert answer["towns"][0] == {
        "code": "28085",
        "name": "Chartres",
        "department": "28",
    }


def test_the_example_needs_nothing(free_port: Callable[[], int]) -> None:
    """Neither the service nor the database."""
    away = f"postgresql://vps@127.0.0.1:{free_port()}/vps"
    app = create_app([], create_sessions(create_engine({"DATABASE_URL": away})))
    with TestClient(app) as client:
        town = client.get("/api/carafe/towns/example").json()
        assert town["example"]
        for network in town["networks"]:
            path = f"/api/carafe/towns/example/networks/{network['code']}"
            answer = client.get(path).json()
            assert (answer["example"], answer["state"]) == (True, "ready")
            assert answer["sheet"]["name"] == network["name"]
        assert client.get(TOWN).status_code == 503
