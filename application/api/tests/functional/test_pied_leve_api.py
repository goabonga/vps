# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of pied leve: the api and a real PostgreSQL."""

import json
import re
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from vps_api.main import clean, create_app
from vps_api.pied_leve import access, routes
from vps_api.pied_leve.limits import MAX_REQUEST, MAX_WHOLE_PLAN, Rate
from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.pied_leve import (
    Assignment,
    Away,
    Event,
    Notice,
    Post,
    Shift,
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


def test_an_absence_is_repaired_and_told(crew: Crew) -> None:
    """Bob, who may serve, goes to the bar, and Cléo takes the car park."""
    assert len(crew.is_absent("Ana")["deserted"]) == 1

    answer = crew.repairs()
    (proposal,) = answer["proposals"]
    assert (proposal["missing"], proposal["proven"]) == (0, True)
    after = crew.accept(answer)

    assert crew.who()["Bar"] == ["Ana", "Bob"]
    assert crew.who()["Parking"] == ["Cléo"]
    assert after["deserted"] == []
    names = {one["id"]: one["name"] for one in after["volunteers"]}
    assert {names[one["volunteer_id"]] for one in after["notices"]} == {"Bob", "Cléo"}


def test_a_proposal_gives_the_numbers_behind_it(crew: Crew) -> None:
    crew.is_absent("Ana")

    (proposal,) = crew.repairs()["proposals"]
    cleo = crew.volunteer("Cléo")["id"]
    (fact,) = next(
        one["facts"] for one in proposal["changes"] if one["volunteer_id"] == cleo
    )

    assert fact["day"] == 4 * 60
    assert (fact["rest"], fact["already_there"], fact["standby"]) == (None, False, True)


def test_when_nobody_can_come_the_reasons_are_told(crew: Crew) -> None:
    crew.is_absent("Ana")
    crew.is_absent("Bob")

    answer = crew.repairs()
    bar = next(one for one in answer["targets"] if "skill" in one["stopped"])

    assert bar["free"] == []
    assert bar["stopped"] == {"away": 2, "skill": 3}
    assert answer["proposals"][0]["missing"] == 1


def test_who_says_no_is_left_out(crew: Crew) -> None:
    crew.is_absent("Bob")
    cleo = crew.volunteer("Cléo")["id"]
    answer = crew.repairs()
    assert answer["proposals"][0]["changes"][0]["volunteer_id"] == cleo
    assert answer["targets"][0]["free"] == [cleo]

    again = crew.repairs(excluded=[cleo])

    assert again["proposals"] == again["targets"][0]["free"] == []


def test_what_has_started_does_not_move(crew: Crew) -> None:
    crew.is_absent("Ana", start=15)

    late = crew.repairs(now=(DAY + timedelta(hours=15)).isoformat())
    over = crew.repairs(now=(DAY + timedelta(hours=19)).isoformat())

    assert late["proposals"] == []
    assert len(late["targets"]) == 1
    assert over["targets"] == []


def test_an_old_proposal_is_refused(crew: Crew) -> None:
    crew.is_absent("Ana")
    answer = crew.repairs()
    crew.is_absent("Cléo")

    refused = crew.accept(answer, status=409)

    assert refused["detail"]["code"] == "changed"


def test_a_change_that_breaks_a_rule_is_refused(crew: Crew) -> None:
    event = crew.event()
    bar, parking, dishes = (one["id"] for one in event["shifts"])
    cleo, dan, bob = (crew.volunteer(one)["id"] for one in ("Cléo", "Dan", "Bob"))

    def refused(volunteer: str, added: list[str], removed: list[str]) -> str:
        change = {"volunteer_id": volunteer, "added": added, "removed": removed}
        body = {"revision": event["revision"], "changes": [change]}
        answer = crew.call("POST", "/event/changes", 422, json=body).json()
        code: str = answer["detail"]["code"]
        return code

    assert refused(cleo, [bar], []) == "broken_rule"  # Without the skill.
    assert refused(cleo, [dishes], []) == "broken_rule"  # Nobody is missing there.
    assert refused(dan, [], [dishes]) == "broken_rule"  # Without Eve.
    assert refused(bob, [], [parking]) == "broken_rule"  # The post would close.
    assert refused(bob, [parking], []) == "bad_change"
    assert refused(bob, [], [bar]) == "bad_change"
    assert refused(bob, [], []) == "bad_change"
    assert crew.event() == event


def test_an_empty_plan_is_filled(client: TestClient) -> None:
    shifts = re.sub(r";[^;\n]*$", ";", SHIFTS, flags=re.MULTILINE)
    shifts = shifts.replace("skill;\n", "skill;team\n")
    crew = Crew(client, new_event(client, shifts=shifts).json()["secret"])

    answer = crew.call("POST", "/event/fills", json={}).json()
    assert answer["proposals"][0]["to_fill"] == 4
    after = crew.accept(answer)

    assert sum(len(names) for names in crew.who().values()) == 4
    assert after["broken"] == []


def test_somebody_who_comes_back_takes_their_shift_again(crew: Crew) -> None:
    crew.is_absent("Ana")
    (away,) = crew.volunteer("Ana")["away"]

    after = crew.call("DELETE", f"/event/absences/{away['id']}").json()

    assert after["deserted"] == []
    crew.call("DELETE", f"/event/absences/{away['id']}", 404)


def test_changes_that_cancel_each_other_are_not_told(
    crew: Crew, sessions: sessionmaker[Session]
) -> None:
    crew.is_absent("Ana")
    crew.accept(crew.repairs())
    crew.is_absent("Cléo")
    crew.is_absent("Bob")
    (cleo,) = crew.volunteer("Cléo")["away"]
    parking = next(
        one["id"]
        for one in crew.event()["shifts"]
        if one["id"] in crew.volunteer("Cléo")["shifts"]
    )
    crew.call("DELETE", f"/event/absences/{cleo['id']}")
    crew.call("DELETE", f"/event/absences/{crew.volunteer('Bob')['away'][0]['id']}")
    bar = next(one for one in crew.volunteer("Bob")["shifts"])
    changes = [
        {
            "volunteer_id": crew.volunteer("Bob")["id"],
            "added": [parking],
            "removed": [bar],
        },
        {
            "volunteer_id": crew.volunteer("Cléo")["id"],
            "added": [],
            "removed": [parking],
        },
    ]
    crew.call("DELETE", f"/event/absences/{crew.volunteer('Ana')['away'][0]['id']}")
    body = {"revision": crew.event()["revision"], "changes": changes}

    after = crew.call("POST", "/event/changes", json=body).json()

    assert after["notices"] == []


def test_the_coordinator_notes_who_was_told(crew: Crew) -> None:
    crew.is_absent("Bob")
    (notice,) = crew.accept(crew.repairs())["notices"]
    path = f"/event/notices/{notice['id']}"

    told = crew.call("PATCH", path, json={"told": True}).json()["notices"][0]
    again = crew.call("PATCH", path, json={"told": False}).json()["notices"][0]

    assert told["told_at"] is not None
    assert again["told_at"] is None


def test_a_volunteer_only_sees_their_own_shifts(crew: Crew) -> None:
    crew.is_absent("Bob")
    crew.accept(crew.repairs())

    answer = crew.as_volunteer("Cléo").call("GET", "/mine")

    own = answer.json()
    assert (own["name"], own["event"], own["contact"]) == (
        *("Cléo", "Fair"),
        "06 39 98 00 00",
    )
    assert [one["post"] for one in own["shifts"]] == ["Parking"]
    assert own["news"] == {"added": [own["shifts"][0]["id"]], "removed": []}
    # Neither their names, nor their contacts, nor their secrets.
    for other in ("Ana", "Bob", "Dan", "Eve"):
        person = crew.volunteer(other)
        for private in (person["name"], person["contact"], person["secret"]):
            assert private not in answer.text
        assert person["id"] not in answer.text


def test_a_volunteer_opens_nothing_else(crew: Crew) -> None:
    ana = crew.as_volunteer("Ana")
    bob = crew.volunteer("Bob")

    ana.call("GET", "/event", 401)
    ana.call("DELETE", "/event", 401)
    ana.call("POST", "/event/repairs", 401, json={})
    ana.call("DELETE", f"/event/volunteers/{bob['id']}", 401)
    ana.call("POST", "/mine/absences", 404, json={"shift_id": bob["shifts"][0]})
    crew.call("GET", "/mine", 401)


def test_a_volunteer_reads_the_news_and_says_no(crew: Crew) -> None:
    crew.is_absent("Bob")
    crew.accept(crew.repairs())
    cleo = crew.as_volunteer("Cléo")

    assert cleo.call("POST", "/mine/seen").json()["news"] is None
    assert crew.event()["notices"][0]["seen_at"] is not None

    (shift,) = cleo.call("GET", "/mine").json()["shifts"]
    own = cleo.call("POST", "/mine/absences", 201, json={"shift_id": shift["id"]})
    assert own.json()["shifts"][0]["absent"] is True
    cleo.call("POST", "/mine/absences", 201, json={"shift_id": shift["id"]})
    assert crew.event()["deserted"] == [shift["id"]]
    assert len(crew.volunteer("Cléo")["away"]) == 1


def test_another_event_cannot_be_touched(client: TestClient, crew: Crew) -> None:
    crew.is_absent("Bob")
    crew.accept(crew.repairs())
    event = crew.event()
    bob = crew.volunteer("Bob")
    other = Crew(client, new_event(client).json()["secret"])

    other.call("DELETE", f"/event/volunteers/{bob['id']}", 404)
    other.call("PATCH", f"/event/volunteers/{bob['id']}", 404, json={"contact": "x"})
    other.call("DELETE", f"/event/absences/{bob['away'][0]['id']}", 404)
    notice = f"/event/notices/{event['notices'][0]['id']}"
    other.call("PATCH", notice, 404, json={"told": True})
    body = {
        "revision": other.event()["revision"],
        "changes": [{"volunteer_id": bob["id"], "added": [], "removed": bob["shifts"]}],
    }
    other.call("POST", "/event/changes", 422, json=body)

    assert crew.event() == event


def test_somebody_offers_to_help_on_the_day(crew: Crew) -> None:
    body = {"name": "Zoé", "contact": "", "skills": ["Adult"]}
    crew.call("POST", "/event/volunteers", 201, json=body)
    crew.is_absent("Ana")

    (change,) = crew.repairs()["proposals"][0]["changes"]

    assert change["volunteer_id"] == crew.volunteer("Zoé")["id"]
    refused = crew.call("POST", "/event/volunteers", 422, json={"name": "zoe"})
    assert refused.json()["detail"]["code"] == "name_twice"


def test_friends_can_stop_waiting_for_each_other(crew: Crew) -> None:
    crew.is_absent("Bob")
    assert crew.repairs(excluded=[crew.volunteer("Cléo")["id"]])["proposals"] == []

    dan = crew.volunteer("Dan")["id"]
    body = {"alone": True, "standby": True, "skills": ["Driver"], "contact": "x"}
    crew.call("PATCH", f"/event/volunteers/{dan}", json=body)

    (change,) = crew.repairs()["proposals"][0]["changes"]
    assert change["volunteer_id"] == dan
    assert crew.volunteer("Dan")["skills"] == ["driver"]


def test_a_volunteer_can_be_forgotten(
    crew: Crew, sessions: sessionmaker[Session]
) -> None:
    ana = crew.as_volunteer("Ana")
    crew.call("DELETE", f"/event/volunteers/{crew.volunteer('Ana')['id']}")

    ana.call("GET", "/mine", 401)
    with sessions() as session:
        assert "Ana" not in session.scalars(select(Volunteer.name)).all()


def rows(sessions: sessionmaker[Session]) -> int:
    tables = (Event, Post, Shift, Volunteer, Away, Assignment, Notice)
    with sessions() as session:
        return sum(
            session.scalar(select(func.count()).select_from(table)) or 0
            for table in tables
        )


def test_an_event_is_deleted_with_everything(
    crew: Crew, sessions: sessionmaker[Session]
) -> None:
    crew.is_absent("Bob")
    crew.accept(crew.repairs())

    crew.call("DELETE", "/event", 204)

    assert rows(sessions) == 0
    crew.call("GET", "/event", 401)


def test_an_event_goes_away_after_its_end(
    client: TestClient, crew: Crew, sessions: sessionmaker[Session]
) -> None:
    expires_at = datetime.fromisoformat(crew.event()["expires_at"]).astimezone(UTC)
    assert expires_at.replace(tzinfo=None) == DAY + timedelta(days=14, hours=23)
    ana = crew.as_volunteer("Ana")
    kept = Crew(client, new_event(client).json()["secret"])
    with sessions.begin() as session:
        old = Event.secret_hash == access.hash_of(crew.secret)
        session.execute(update(Event).where(old).values(expires_at=func.now()))

    # At once for the links, then in the database.
    crew.call("GET", "/event", 401)
    ana.call("GET", "/mine", 401)
    clean(sessions)

    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Event)) == 1
    kept.event()


def test_the_api_cleans_while_it_runs(sessions: sessionmaker[Session]) -> None:
    app = create_app([], sessions)
    crew = Crew(TestClient(app), new_event(TestClient(app)).json()["secret"])
    with sessions.begin() as session:
        session.execute(update(Event).values(expires_at=func.now()))

    deadline = time.monotonic() + 20
    with TestClient(app):
        while rows(sessions) and time.monotonic() < deadline:
            time.sleep(0.05)

    crew.call("GET", "/event", 401)
    assert rows(sessions) == 0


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


def test_the_example_opens_in_one_click(client: TestClient) -> None:
    crew = Crew(client, client.post(f"{PREFIX}/examples").json()["secret"])

    event = crew.event()
    assert (len(event["volunteers"]), len(event["posts"])) == (60, 12)
    assert event["broken"] == []
    assert len(event["deserted"]) == 4
    answer = crew.repairs()
    assert answer["proposals"][0]["missing"] == 0
    assert crew.accept(answer)["broken"] == []


@pytest.mark.parametrize(
    "secret", ["", "x", "piedleve_coordinator_x", "piedleve_coordinator_é"]
)
def test_a_wrong_secret_opens_nothing(client: TestClient, secret: str) -> None:
    headers = {b"Authorization": f"Bearer {secret}".encode()}

    for path in ("/event", "/mine"):
        assert client.get(PREFIX + path, headers=headers).status_code == 401


def test_guessing_is_slowed_down(client: TestClient, crew: Crew) -> None:
    answers = [
        client.get(f"{PREFIX}/event") for _ in range(routes.BAD_SECRETS.count + 1)
    ]

    assert answers[-1].status_code == 429
    assert int(answers[-1].headers["retry-after"]) > 0
    crew.event()


def test_the_events_are_limited(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(routes, "NEW_EVENTS", Rate(2, 3600))
    new_event(client)
    client.post(f"{PREFIX}/examples")

    assert new_event(client, 429).json()["detail"]["code"] == "too_many"

    monkeypatch.setattr(routes, "NEW_EVENTS", Rate(9, 3600))
    monkeypatch.setattr(routes, "MAX_EVENTS", 2)
    assert new_event(client, 503).json()["detail"]["code"] == "full"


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


def test_too_much_is_refused(client: TestClient, crew: Crew) -> None:
    large = "x" * MAX_WHOLE_PLAN
    assert new_event(client, 413, people=large).json()["detail"]["code"] == "too_large"
    body = json.dumps({"now": "x" * MAX_REQUEST})
    crew.call("POST", "/event/repairs", 413, content=body)


@pytest.mark.parametrize(
    "value",
    [
        "\x00",
        "\ud800",
        "\u202e",
        "' OR 1=1 --",
        "=cmd()",
        "x" * 5000,
        {},
        [],
        None,
        1e400,
    ],
)
def test_hostile_values_make_no_error(
    client: TestClient, crew: Crew, value: Any
) -> None:
    body = json.dumps(value)
    bob = crew.volunteer("Bob")["id"]
    calls = [
        ("POST", "/events", f'{{"name":{body},"people":{body},"shifts":{body}}}'),
        ("POST", "/event/absences", f'{{"volunteer_id":{body},"starts_at":{body}}}'),
        ("POST", "/event/repairs", f'{{"now":{body},"excluded":{body}}}'),
        ("POST", "/event/changes", f'{{"revision":{body},"changes":{body}}}'),
        ("POST", "/event/volunteers", f'{{"name":{body},"skills":[{body}]}}'),
        ("PATCH", f"/event/volunteers/{bob}", f'{{"contact":{body},"skills":{body}}}'),
        ("PATCH", "/event/notices/x", body),
    ]

    for method, path, content in calls:
        headers = {
            "Authorization": f"Bearer {crew.secret}",
            "Content-Type": "application/json",
        }
        answer = client.request(method, PREFIX + path, content=content, headers=headers)
        assert answer.status_code < 500, (path, answer.text)
    crew.event()


def test_an_absence_far_away_is_bounded(crew: Crew) -> None:
    body = {
        "volunteer_id": crew.volunteer("Bob")["id"],
        "starts_at": "0001-01-01T00:00:00",
        "ends_at": "9999-12-31T23:59:59",
    }
    crew.call("POST", "/event/absences", 422, json=body)
    crew.call(
        "POST", "/event/absences", 422, json={**body, "starts_at": "2027-01-01T00:00Z"}
    )


def test_the_answers_are_not_kept_by_a_cache(crew: Crew) -> None:
    assert crew.call("GET", "/event").headers["cache-control"] == "no-store"


def test_a_database_that_is_away_is_said() -> None:
    nowhere = {"DATABASE_URL": "postgresql://vps@127.0.0.1:1/vps"}
    sessions = create_sessions(create_engine(nowhere))
    clean(sessions)

    answer = TestClient(create_app([], sessions)).post(
        f"{PREFIX}/events", json={"name": "Fair", "people": PEOPLE, "shifts": SHIFTS}
    )

    assert answer.status_code == 503
    assert answer.json()["detail"]["code"] == "unavailable"
