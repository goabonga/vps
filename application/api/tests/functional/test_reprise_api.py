# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: a site is followed from report to report, on a real PostgreSQL."""

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from vps_api.main import create_app
from vps_api.reprise import limits, routes
from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.reprise import Fault, Key, Mark, Report, Sighting, Site

Json = dict[str, Any]


@pytest.fixture
def sessions(database_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine({"DATABASE_URL": database_url})
    yield create_sessions(engine)
    engine.dispose()


@pytest.fixture
def api(sessions: sessionmaker[Session]) -> Iterator[TestClient]:
    with TestClient(create_app([], sessions), raise_server_exceptions=False) as client:
        yield client


class Agency:
    """Who follows a site, with one of its links."""

    def __init__(self, api: TestClient, secret: str) -> None:
        self.api = api
        self.headers = {"Authorization": f"Bearer {secret}"}

    def ask(self, method: str, path: str, **options: Any) -> httpx.Response:
        url = f"/api/reprise{path}"
        response: httpx.Response = self.api.request(
            method, url, headers=self.headers, **options
        )
        return response

    def done(self, method: str, path: str, **options: Any) -> Any:
        response = self.ask(method, path, **options)
        assert response.is_success, response.text
        return response.json() if response.content else None

    def refused(self, method: str, path: str, **options: Any) -> tuple[int, str]:
        response = self.ask(method, path, **options)
        return response.status_code, response.json()["detail"]["code"]

    def send(self, *pages: Json) -> Any:
        return self.done("POST", "/reports", json=list(pages))

    def fault(self, number: int) -> Any:
        return self.done("GET", f"/faults/{number}")

    def say(self, number: int, kind: str, text: str = "") -> None:
        self.done("POST", f"/faults/{number}/notes", json={"kind": kind, "text": text})


@pytest.fixture
def agency(api: TestClient) -> Agency:
    response = api.post("/api/reprise/sites", json={"name": "The shop"})
    assert response.status_code == 201
    return Agency(api, response.json()["secret"])


def axe(path: str, day: int, *snippets: str, passed: tuple[str, ...] = ()) -> Json:
    """What axe-core says of a page, with one rule."""

    def result(found: tuple[str, ...]) -> list[Json]:
        nodes = [{"html": snippet, "target": ["main > a"]} for snippet in found]
        tags = ["wcag244", "RGAA-6.1.1"]
        one = {"id": "link-name", "impact": "serious", "tags": tags, "help": "Links"}
        return [{**one, "nodes": nodes}]

    return {
        "url": f"https://shop.example{path}",
        "timestamp": f"2026-03-{day:02}T09:00:00Z",
        "testEngine": {"name": "axe-core", "version": "4.14.0"},
        "violations": result(snippets) if snippets else [],
        "passes": result(passed) if passed or not snippets else [],
        "incomplete": [],
        "inapplicable": [],
    }


OLD = '<a class="card__more" href="/p/lamp"></a>'
NEW = '<a class="Link_root__a1B2c" href="/p/lamp"></a>'


def test_a_fault_is_followed_until_it_is_corrected_and_when_it_comes_back(
    agency: Agency,
) -> None:
    first = agency.send(axe("/", 1, OLD, OLD), axe("/shop", 1, OLD))
    assert first["new"] == [1] and first["components"] == 1

    moved = agency.send(axe("/", 2, NEW), axe("/shop", 2, NEW))
    assert moved["alike"] == [1] and moved["new"] == []

    # Only a part of the site is looked at.
    assert agency.send(axe("/", 3))["fixed"] == []
    assert agency.fault(1)["state"] == "open"
    fixed = agency.send(axe("/shop", 4, passed=(NEW,)))
    assert fixed["fixed"] == [1]

    found = agency.fault(1)
    assert found["state"] == "fixed" and found["proof"] == "absent"
    assert found["thread"] == "xx~o"
    assert [(one["path"], one["proof"]) for one in found["pages"]] == [
        ("/", "absent"),
        ("/shop", "passed"),
    ]
    assert [one["how"] for one in found["marks"]] == ["new", "alike"]

    assert agency.send(axe("/", 5, OLD))["returned"] == [1]
    assert agency.fault(1)["state"] == "returned"


def test_a_question_waits_for_a_person_who_says_it_is_the_same(agency: Agency) -> None:
    agency.send(axe("/", 1, '<a class="logo" href="/"></a>'))

    told = agency.send(axe("/", 2, '<a class="brand" href="#top"></a>'))

    assert told["asked"] == [2] and told["fixed"] == []
    assert agency.fault(2)["maybe"]["number"] == 1
    assert agency.fault(1)["asked_by"] == [2]
    answer = agency.done("POST", "/faults/2/likeness", json={"number": 1, "same": True})
    assert answer == {"number": 1}
    found = agency.fault(1)
    assert found["state"] == "open" and found["thread"] == "xx"
    assert found["asked_by"] == [] and found["looks"] == 2
    # The next report remembers it.
    again = agency.send(axe("/", 3, '<a class="brand" href="#top"></a>'))
    assert again["asked"] == again["new"] == []

    # And a mistake can be undone.
    mark = found["marks"][1]["id"]
    apart = agency.done("POST", "/faults/1/apart", json={"mark": mark})["number"]
    assert agency.fault(apart)["thread"] == " xx"
    assert agency.fault(1)["state"] == "fixed"


def test_a_question_is_not_asked_again_once_refused(agency: Agency) -> None:
    agency.send(axe("/", 1, '<a class="logo" href="/"></a>'))
    agency.send(axe("/", 2, '<a class="brand" href="#top"></a>'))

    agency.done("POST", "/faults/2/likeness", json={"number": 1, "same": False})

    site = agency.done("GET", "/site")
    assert [one["state"] for one in site["faults"]] == ["fixed", "open"]
    assert all(one["maybe"] is None for one in site["faults"])


def test_the_last_report_can_be_taken_back(agency: Agency) -> None:
    page = axe("/", 1, OLD)
    agency.send(page)
    agency.send(axe("/", 2, '<a class="x" href="/x">x</a>', passed=(OLD,)))
    before = agency.done("GET", "/site")
    assert len(before["faults"]) == 2

    agency.done("DELETE", "/reports/last")

    site = agency.done("GET", "/site")
    assert [one["state"] for one in site["faults"]] == ["open"]
    assert agency.refused("POST", "/reports", json=[page]) == (409, "already_sent")
    agency.done("DELETE", "/reports/last")
    assert agency.refused("DELETE", "/reports/last") == (404, "no_report")
    agency.send(page)


def test_a_report_must_be_the_most_recent_one(agency: Agency) -> None:
    agency.send(axe("/", 5, OLD))

    assert agency.refused("POST", "/reports", json=axe("/", 4, OLD)) == (409, "too_old")


def test_a_new_fault_says_when_nobody_could_see_it_before(agency: Agency) -> None:
    agency.send(axe("/", 1, OLD))
    contrast = axe("/", 2, '<a class="buy">Buy</a>')
    contrast["violations"][0]["id"] = "color-contrast"
    agency.send(contrast)
    agency.send(axe("/help", 3, '<a class="help" href="/h"></a>'))
    agency.send(axe("/", 4, '<a class="top" href="/t"></a>'))

    site = agency.done("GET", "/site")

    assert [one["since"] for one in site["faults"]] == ["first", "rule", "page", "new"]


def test_a_person_adds_what_no_tool_sees(agency: Agency) -> None:
    body = {
        "title": "The error is not announced",
        "who": "A blind person does not know that the form was refused",
        "pages": ["https://shop.example/contact?utm_source=x", "contact"],
        "impact": "serious",
        "criterion": "11.10",
    }
    number = agency.done("POST", "/faults", json=body)["number"]

    found = agency.fault(number)
    assert found["rule"] is None and found["since"] == "person"
    assert [one["path"] for one in found["pages"]] == ["/contact"]
    agency.say(number, "verified", "Tried with NVDA")
    assert agency.fault(number)["proof"] == "human"
    agency.say(number, "still", "")
    assert agency.fault(number)["state"] == "returned"
    # A report says nothing of it.
    agency.send(axe("/contact", 1))
    assert agency.fault(number)["state"] == "returned"


def test_a_fault_that_was_dismissed_stays_so_in_another_markup(agency: Agency) -> None:
    agency.send(axe("/", 1, OLD))
    assert (
        agency.ask("POST", "/faults/1/notes", json={"kind": "dismissed"}).status_code
        == 422
    )
    agency.say(1, "dismissed", "The name is given by a script")

    agency.send(axe("/", 2, NEW))

    (one,) = agency.done("GET", "/site")["faults"]
    assert one["state"] == "dismissed" and one["reason"].startswith("The name")


def test_each_link_only_does_what_it_is_for(agency: Agency, api: TestClient) -> None:
    agency.send(axe("/", 1, OLD))
    reader, sender = (
        Agency(api, agency.done("POST", "/keys", json={"role": role})["secret"])
        for role in ("reader", "sender")
    )

    assert reader.done("GET", "/site")["role"] == "reader"
    assert reader.fault(1)["number"] == 1
    note = {"kind": "claimed"}
    for method, path, body in (
        ("POST", "/reports", axe("/", 2)),
        ("POST", "/faults/1/notes", note),
        ("POST", "/keys", {"role": "owner"}),
        ("DELETE", "/site", None),
        ("DELETE", "/reports/last", None),
    ):
        assert reader.refused(method, path, json=body) == (403, "not_allowed")
    assert sender.send(axe("/", 2, OLD))["number"] == 2
    assert sender.refused("GET", "/site") == (403, "not_allowed")
    assert agency.done("GET", "/site")["keys"] == ["owner", "reader", "sender"]

    agency.done("DELETE", "/keys/reader")
    assert reader.refused("GET", "/site") == (401, "unknown_link")
    renewed = agency.done("POST", "/keys", json={"role": "owner"})["secret"]
    assert agency.refused("GET", "/site") == (401, "unknown_link")
    assert Agency(api, renewed).done("GET", "/site")["name"] == "The shop"


def test_a_site_never_sees_another_one(agency: Agency, api: TestClient) -> None:
    agency.send(axe("/", 1, OLD))
    secret = api.post("/api/reprise/sites", json={"name": "Other"}).json()["secret"]
    other = Agency(api, secret)

    assert other.done("GET", "/site")["faults"] == []
    assert other.refused("GET", "/faults/1") == (404, "no_fault")
    note = {"kind": "claimed"}
    assert other.refused("POST", "/faults/1/notes", json=note) == (404, "no_fault")


def test_the_secret_is_never_written(
    agency: Agency, sessions: sessionmaker[Session]
) -> None:
    secret = agency.headers["Authorization"].removeprefix("Bearer ")
    with sessions() as session:
        (stored,) = session.scalars(select(Key.hash)).all()

    assert len(secret) == len("reprise_owner_") + 43
    assert secret.encode() not in stored and len(stored) == 32


def test_a_site_is_deleted_with_all_that_it_had(
    agency: Agency, sessions: sessionmaker[Session]
) -> None:
    agency.send(axe("/", 1, OLD))

    agency.done("DELETE", "/site")

    assert agency.refused("GET", "/site") == (401, "unknown_link")
    with sessions() as session:
        for model in (Site, Key, Report, Fault, Mark, Sighting):
            assert session.scalar(select(func.count()).select_from(model)) == 0


def test_a_site_that_nobody_opens_expires(
    agency: Agency, api: TestClient, sessions: sessionmaker[Session]
) -> None:
    moment = datetime.now(UTC)
    with sessions.begin() as session:
        session.execute(update(Site).values(expires_at=moment + timedelta(days=9)))
    agency.done("GET", "/site")
    with sessions() as session:
        until = session.scalar(select(Site.expires_at))
    assert until and until > moment + timedelta(days=360)

    with sessions.begin() as session:
        session.execute(update(Site).values(expires_at=moment - timedelta(days=1)))
    assert agency.refused("GET", "/site") == (401, "unknown_link")
    api.post("/api/reprise/sites", json={"name": "Next"})
    with sessions() as session:
        assert session.scalars(select(Site.name)).all() == ["Next"]


def test_the_example_shows_each_thing_that_the_product_does(api: TestClient) -> None:
    response = api.post("/api/reprise/example")
    assert response.status_code == 201
    visitor = Agency(api, response.json()["secret"])

    site = visitor.done("GET", "/site")

    assert site["example"] and len(site["reports"]) == 4
    assert site["reports"][0]["occurrences"] == 111
    states = {one["state"] for one in site["faults"]}
    assert states == {"open", "claimed", "doubt", "fixed", "dismissed"}
    by_name = {(one["rule"], one["component"]): one for one in site["faults"]}
    # Its markup was written again between the first report and the second one.
    social = by_name["axe:link-name", "a.footer-social"]
    assert social["thread"] == "xxxx" and social["contradicted"]
    search = by_name["axe:button-name", "button.search-go"]
    assert (search["thread"], search["returns"], search["state"]) == (
        "x~xo",
        1,
        "fixed",
    )
    assert by_name["axe:color-contrast", "s.card-was"]["maybe"]["number"]


@pytest.mark.parametrize(
    "authorization",
    ["", "Bearer", "Bearer x", "Basic a", "Bearer reprise_owner_" + "a" * 43, "é" * 9],
)
def test_a_wrong_secret_opens_nothing(api: TestClient, authorization: str) -> None:
    headers = {"Authorization": authorization.encode()}

    assert api.get("/api/reprise/site", headers=headers).status_code == 401
    answer = api.post("/api/reprise/reports", headers=headers, content=b"[]")
    assert answer.status_code == 401


def test_the_guesses_are_counted(api: TestClient) -> None:
    codes = [
        api.get("/api/reprise/site").status_code
        for _ in range(routes.BAD_SECRETS.count + 1)
    ]

    assert codes[-2:] == [401, 429]


def test_the_large_bodies_are_refused(
    agency: Agency, monkeypatch: pytest.MonkeyPatch
) -> None:
    large = "a" * (limits.MAX_BODY + 1)
    body = {"kind": "comment", "text": large}
    assert agency.refused("POST", "/faults/1/notes", json=body) == (413, "too_large")

    monkeypatch.setattr(routes, "MAX_BYTES", 100)
    assert agency.refused("POST", "/reports", content=b" " * 101) == (413, "too_large")


HOSTILE: list[bytes] = [
    b"",
    b"null",
    b"[]",
    b"{",
    b"\xff",
    b"[" * 9000,
    b'{"a": NaN}',
    json.dumps({"name": "\x00"}).encode(),
    b'{"name": "\\ud800"}',
    b'{"name": "' + "\u202e".encode() + b'x"}',
    b'{"number": 1e999, "same": true, "mark": -1}',
    b'{"number": 99999999999999999999, "same": true, "mark": 99999999999999999999}',
    b'{"kind": "comment", "text": "\\u0000"}',
    b'{"title": "aaa", "pages": ["\\u0000"], "impact": "minor"}',
    b'{"title": "aaa", "pages": ["https://[x"], "impact": "minor"}',
]


@pytest.mark.parametrize("body", HOSTILE)
def test_no_route_breaks_on_what_it_does_not_expect(
    agency: Agency, body: bytes
) -> None:
    headers = {**agency.headers, "Content-Type": "application/json"}
    for path in (
        *("sites", "keys", "reports", "reports?page=%00", "faults", "faults/1/notes"),
        *("faults/1/likeness", "faults/1/apart", "faults/0/notes", "faults/x/notes"),
        "faults/99999999999999999999/apart",
    ):
        response = agency.api.post(
            f"/api/reprise/{path}", content=body, headers=headers
        )
        assert response.status_code < 500, (path, response.text)


def test_an_error_does_not_repeat_what_was_sent(agency: Agency) -> None:
    response = agency.ask("POST", "/faults/1/notes", json={"kind": "private-word"})

    assert response.status_code == 422
    assert "private-word" not in response.text


def test_the_answers_are_not_kept_by_a_cache(agency: Agency) -> None:
    assert agency.ask("GET", "/site").headers["cache-control"] == "no-store"


def test_a_database_that_is_away_is_said() -> None:
    engine = create_engine({"DATABASE_URL": "postgresql://vps@127.0.0.1:1/vps"})
    client = TestClient(create_app([], create_sessions(engine)))

    response = client.post("/api/reprise/sites", json={"name": "a"})

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "unavailable"
