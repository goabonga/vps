# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of pied leve: the api and a real PostgreSQL."""

from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from vps_api.main import create_app
from vps_api.pied_leve import routes
from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.pied_leve import (
    Event,
    Volunteer,
)

PREFIX = "/api/pied-leve"
DAY = (datetime.now() + timedelta(days=30)).replace(
    hour=0, minute=0, second=0, microsecond=0
)
PEOPLE = """name;contact;skills;with;stands in
Ana;06 39 98 00 01;adult;;
Bob;06 39 98 00 02;adult;;
Cléo;06 39 98 00 03;;;yes
Dan;dan@example.org;;Eve;
Eve;eve@example.org;;;
"""
SHIFTS = f"""post;place;day;start;end;needed;minimum;skill;team
Bar;Hall;{DAY:%Y-%m-%d};14:00;18:00;1;1;adult;Ana
Parking;Field;{DAY:%Y-%m-%d};14:00;18:00;1;1;;Bob
Dishes;Hall;{DAY:%Y-%m-%d};20:00;23:00;2;1;;Dan, Eve
"""


class Crew:
    """Somebody with a link."""

    def __init__(self, client: TestClient, secret: str) -> None:
        self.http, self.secret = client, secret

    def call(
        self, method: str, path: str, status: int = 200, **options: Any
    ) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self.secret}"}
        answer: httpx.Response = self.http.request(
            method, PREFIX + path, headers=headers, **options
        )
        assert answer.status_code == status, answer.text
        return answer

    def event(self) -> Any:
        return self.call("GET", "/event").json()

    def volunteer(self, name: str) -> Any:
        return next(one for one in self.event()["volunteers"] if one["name"] == name)

    def as_volunteer(self, name: str) -> "Crew":
        return Crew(self.http, self.volunteer(name)["secret"])

    def is_absent(self, name: str, start: int = 6, end: int = 30) -> Any:
        body = {
            "volunteer_id": self.volunteer(name)["id"],
            "starts_at": (DAY + timedelta(hours=start)).isoformat(),
            "ends_at": (DAY + timedelta(hours=end)).isoformat(),
        }
        return self.call("POST", "/event/absences", 201, json=body).json()

    def repairs(self, **question: Any) -> Any:
        return self.call("POST", "/event/repairs", json=question).json()

    def accept(self, answer: Any, index: int = 0, status: int = 200) -> Any:
        changes = [
            {key: one[key] for key in ("volunteer_id", "added", "removed")}
            for one in answer["proposals"][index]["changes"]
        ]
        body = {"revision": answer["revision"], "changes": changes}
        return self.call("POST", "/event/changes", status, json=body).json()

    def who(self) -> dict[str, list[str]]:
        """The people of each post, by name."""
        event = self.event()
        posts = {one["id"]: one["name"] for one in event["posts"]}
        shifts = {one["id"]: posts[one["post_id"]] for one in event["shifts"]}
        found: dict[str, list[str]] = {}
        for person in event["volunteers"]:
            for shift in person["shifts"]:
                found.setdefault(shifts[shift], []).append(person["name"])
        return found


@pytest.fixture
def sessions(database_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine({"DATABASE_URL": database_url})
    yield create_sessions(engine)
    engine.dispose()


@pytest.fixture
def client(sessions: sessionmaker[Session]) -> TestClient:
    return TestClient(create_app([], sessions))


def new_event(client: TestClient, status: int = 201, **more: Any) -> httpx.Response:
    body = {"name": "Fair", "people": PEOPLE, "shifts": SHIFTS, **more}
    answer: httpx.Response = client.post(f"{PREFIX}/events", json=body)
    assert answer.status_code == status, answer.text
    return answer


@pytest.fixture
def crew(client: TestClient) -> Crew:
    answer = new_event(client, contact="06 39 98 00 00")
    return Crew(client, answer.json()["secret"])


def test_an_event_opens_from_two_sheets(crew: Crew) -> None:
    event = crew.event()

    assert (event["name"], event["contact"]) == ("Fair", "06 39 98 00 00")
    assert crew.who() == {
        "Bar": ["Ana"],
        "Parking": ["Bob"],
        "Dishes": ["Dan", "Eve"],
    }
    assert event["deserted"] == event["broken"] == event["notices"] == []


def test_no_secret_is_kept(crew: Crew, sessions: sessionmaker[Session]) -> None:
    secrets = [crew.secret, *(one["secret"] for one in crew.event()["volunteers"])]
    assert len(set(secrets)) == 6

    with sessions() as session:
        events = session.scalars(select(Event)).all()
        people = session.scalars(select(Volunteer)).all()
        kept = str([vars(one) for one in (*events, *people)])

    for secret in secrets:
        assert secret not in kept
        assert secret.split("_", 2)[2] not in kept


def test_guessing_is_slowed_down(client: TestClient, crew: Crew) -> None:
    answers = [
        client.get(f"{PREFIX}/event") for _ in range(routes.BAD_SECRETS.count + 1)
    ]

    assert answers[-1].status_code == 429
    assert int(answers[-1].headers["retry-after"]) > 0
    crew.event()


def test_a_sheet_that_cannot_be_read_says_where(client: TestClient) -> None:
    detail = new_event(
        client, 422, shifts=SHIFTS.replace("18:00", "tomorrow", 1)
    ).json()["detail"]

    assert detail["code"] == "sheets"
    assert detail["problems"] == [
        {"sheet": "shifts", "line": 2, "code": "bad_time", "value": "tomorrow"}
    ]


@pytest.mark.parametrize(("days", "code"), [(-60, "over"), (600, "too_far")])
def test_an_event_is_not_over_nor_far(client: TestClient, days: int, code: str) -> None:
    day = DAY + timedelta(days=days)
    shifts = SHIFTS.replace(f"{DAY:%Y-%m-%d}", f"{day:%Y-%m-%d}")

    assert new_event(client, 422, shifts=shifts).json()["detail"]["code"] == code


def test_the_answers_are_not_kept_by_a_cache(crew: Crew) -> None:
    assert crew.call("GET", "/event").headers["cache-control"] == "no-store"
