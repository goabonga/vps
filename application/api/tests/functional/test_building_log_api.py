# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of the log of a building: the routes on a real PostgreSQL."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from vps_api.building_log import access, buildings, limits
from vps_api.building_log.limits import Rate
from vps_api.main import create_app
from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.building_log import Building, Entry

ROOT = "/api/building-log"
TODAY = datetime.now(UTC).date()


@pytest.fixture
def sessions(database_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine({"DATABASE_URL": database_url})
    yield create_sessions(engine)
    engine.dispose()


@pytest.fixture
def client(sessions: sessionmaker[Session]) -> TestClient:
    # A real error 500 would raise in the test.
    return TestClient(create_app([], sessions))


class Link:
    """Somebody with a link."""

    def __init__(self, client: TestClient, secret: str) -> None:
        self.client = client
        self.secret = secret

    def call(self, method: str, path: str, status: int = 200, body: Any = None) -> Any:
        answer = self.client.request(
            method,
            ROOT + path,
            json=body,
            headers={"Authorization": f"Bearer {self.secret}"},
        )
        assert answer.status_code == status, answer.text
        return answer.json() if answer.content else None

    def refused(self, method: str, path: str, status: int, body: Any = None) -> str:
        code: str = self.call(method, path, status, body)["detail"]["code"]
        return code

    def share(self, *shares: int, total: int | None = None) -> int:
        """Lots with these shares of one key, whose number it gives."""
        lots = [{"name": f"Lot {number}"} for number in range(1, len(shares) + 1)]
        key = {"name": "General", "total": total or sum(shares), "shares": shares}
        self.call("PUT", "/shares", 204, {"lots": lots, "keys": [key]})
        number: int = self.call("GET", "/shares")["keys"][0]["id"]
        return number


def works(**more: Any) -> dict[str, Any]:
    body = {"kind": "work", "part": "roof", "title": "New roof"}
    return {**body, "received_on": str(TODAY), "guarantees": ["ten_year"], **more}


def months_ago(count: int) -> str:
    return str(TODAY.replace(day=1) - timedelta(days=30 * count))


def opened(client: TestClient, path: str = "/buildings", body: Any = None) -> Link:
    answer = client.post(ROOT + path, json=body or {"name": "12 rue Haute"})
    assert answer.status_code == 201, answer.text
    return Link(client, answer.json()["secret"])


@pytest.fixture
def owner(client: TestClient) -> Link:
    return opened(client)


# The links.


def test_a_building_is_opened_by_its_secret_only(
    owner: Link, client: TestClient, sessions: sessionmaker[Session]
) -> None:
    building = owner.call("GET", "/building")

    assert building["name"] == "12 rue Haute"
    assert building["editor"] is True
    with sessions() as session:
        kept = session.execute(text("SELECT * FROM building_log_building")).one()
        assert owner.secret not in str(kept)
    for header in (
        *("", "Bearer", "Bearer x", f"Basic {owner.secret}"),
        *(f"Bearer {owner.secret}x", f"Bearer {owner.secret[:-1]}"),
        *("Bearer mc_edit_", f"Bearer mc_edit_{'x' * 5000}"),
        f"Bearer {owner.secret.replace('mc_edit_', 'mc_read_')}",
    ):
        answer = client.get(f"{ROOT}/building", headers={"Authorization": header})
        assert answer.status_code == 401, header


def test_the_answers_are_not_stored(owner: Link, client: TestClient) -> None:
    assert client.get(f"{ROOT}/building").headers["cache-control"] == "no-store"


def test_a_building_is_renamed_then_deleted_with_all_it_holds(
    owner: Link, sessions: sessionmaker[Session]
) -> None:
    owner.call("PUT", "/building", 204, {"name": "  14  rue Haute "})
    assert owner.call("GET", "/building")["name"] == "14 rue Haute"
    owner.call("POST", "/entries", 201, works())

    owner.call("DELETE", "/building", 204)

    owner.refused("GET", "/building", 401)
    with sessions() as session:
        for model in (Building, Entry):
            assert session.scalar(select(func.count()).select_from(model)) == 0


@pytest.mark.parametrize(
    ("days", "filled", "kept"),
    [
        (3 * 365 - 2, True, True),
        (3 * 365 + 2, True, False),
        (8, False, False),
        (6, False, True),
    ],
)
def test_what_nobody_uses_is_deleted(
    client: TestClient,
    sessions: sessionmaker[Session],
    days: int,
    filled: bool,
    kept: bool,
) -> None:
    old = opened(client)
    if filled:
        old.call("POST", "/entries", 201, works())
    then = datetime.now(UTC) - timedelta(days=days)
    with sessions.begin() as session:
        session.execute(update(Building).values(created_at=then, used_at=then))

    opened(client)

    with sessions() as session:
        assert session.scalar(select(func.count(Building.id))) == (2 if kept else 1)


def test_an_expired_building_does_not_open(
    owner: Link, sessions: sessionmaker[Session]
) -> None:
    then = datetime.now(UTC) - timedelta(days=4 * 365)
    with sessions.begin() as session:
        session.execute(update(Building).values(used_at=then))

    owner.refused("GET", "/building", 401)


def test_using_a_building_puts_off_its_end(
    owner: Link, sessions: sessionmaker[Session]
) -> None:
    owner.share(1)
    with sessions.begin() as session:
        session.execute(
            update(Building).values(used_at=datetime.now(UTC) - timedelta(days=900))
        )

    owner.call("GET", "/building")

    expected = str(TODAY + access.UNUSED)
    assert owner.call("GET", "/building")["expires_on"] == expected


# The lots and the expenses.


def test_a_removed_number_is_never_given_again(owner: Link) -> None:
    owner.share(1, 1)
    numbers = {lot["id"] for lot in owner.call("GET", "/shares")["lots"]}
    owner.share(1, 1)

    assert not numbers & {lot["id"] for lot in owner.call("GET", "/shares")["lots"]}
    stale = {"lots": [{"id": min(numbers), "name": "Back"}], "keys": []}
    assert owner.refused("PUT", "/shares", 409, stale) == "changed"


# The log.


def test_what_is_due_comes_in_order(owner: Link) -> None:
    check = {"kind": "check", "part": "lift", "title": "Lift", "every": 60}
    never = owner.call("POST", "/entries", 201, check)["id"]
    late = {**check, "done_on": [months_ago(61), months_ago(130)]}
    late_id = owner.call("POST", "/entries", 201, late)["id"]
    works_id = owner.call("POST", "/entries", 201, works())["id"]
    end = TODAY + timedelta(days=20)
    contract = {"kind": "contract", "part": "lift", "title": "Upkeep"}
    contract |= {"starts_on": months_ago(10), "ends_on": str(end)}
    ends = owner.call("POST", "/entries", 201, contract)["id"]
    renewed = {**contract, "renewal": 12, "notice": 1}
    renews = owner.call("POST", "/entries", 201, renewed)["id"]

    due = owner.call("GET", "/entries")["due"]

    found = [(item["entry"], item["what"]) for item in due]
    assert found[:2] == [(never, "check"), (late_id, "check")]
    assert set(found[2:4]) == {(ends, "contract_end"), (renews, "renews")}
    assert found[4:] == [(works_id, "ten_year")]
    assert due[0]["on"] is None and due[1]["days"] < 0


def test_a_line_is_changed_then_deleted(owner: Link, client: TestClient) -> None:
    identifier = owner.call("POST", "/entries", 201, works())["id"]
    event = {"kind": "event", "part": "stairs", "title": "Leak"}
    event["happened_on"] = "2026-01-02"
    stranger = opened(client)

    assert stranger.refused("PUT", f"/entries/{identifier}", 404, event) == "not_found"
    owner.call("PUT", f"/entries/{identifier}", 204, event)
    (line,) = owner.call("GET", "/entries")["entries"]
    assert (line["id"], line["kind"], line["title"]) == (identifier, "event", "Leak")
    assert stranger.refused("DELETE", f"/entries/{identifier}", 404) == "not_found"
    owner.call("DELETE", f"/entries/{identifier}", 204)
    assert owner.call("GET", "/entries")["entries"] == []


# The file of the next volunteer.


# What a hostile client sends.


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/buildings", {"name": ""}),
        ("/buildings", {"name": "a\x00b"}),
        ("/buildings", {"name": "\u202egnp.exe"}),
        ("/buildings", {"name": "x" * 81}),
        ("/buildings", {"name": "x", "example": True}),
        ("/buildings", []),
        ("/entries", works(part="moon")),
        ("/entries", works(received_on="0001-01-01")),
        ("/entries", works(received_on="9999-12-31")),
        ("/entries", works(guarantees=["ten_year"] * 4)),
        ("/entries", {**works(), "kind": "check", "every": 0}),
        ("/entries", {"kind": "nothing"}),
    ],
)
def test_what_makes_no_sense_is_refused(owner: Link, path: str, body: Any) -> None:
    problems = owner.call("POST", path, 422, body)["detail"]

    assert all(set(problem) == {"loc", "msg", "type"} for problem in problems)


@pytest.mark.parametrize(
    "body",
    [b"", b"{", b"\xff\xfe", b"[" * 60_000, b'{"name": "\\ud800"}', b"9" * 6000],
)
def test_a_body_that_is_not_json_is_not_an_error_500(
    client: TestClient, body: bytes
) -> None:
    headers = {"Content-Type": "application/json"}
    answer = client.post(f"{ROOT}/buildings", content=body, headers=headers)

    assert answer.status_code in (400, 422)


def test_the_shares_are_checked(owner: Link) -> None:
    key = {"name": "A", "total": 1, "shares": [1]}
    lot = {"name": "Lot"}
    for body, code in (
        ({"lots": [lot, {"name": "LOT"}], "keys": []}, "same_name"),
        ({"lots": [lot], "keys": [key, key]}, "same_name"),
        ({"lots": [lot], "keys": [{**key, "shares": []}]}, "missing_share"),
    ):
        assert owner.refused("PUT", "/shares", 422, body) == code
    owner.call(
        "PUT", "/shares", 422, {"lots": [lot], "keys": [{**key, "shares": [-1]}]}
    )


def test_too_large_a_body_is_refused(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    large = {"name": "x" * limits.MAX_REQUEST}
    assert client.post(f"{ROOT}/buildings", json=large).status_code == 413


def test_the_requests_are_counted(
    owner: Link, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(buildings, "CREATIONS", Rate(1, 3600))
    monkeypatch.setattr(access, "WRITES", Rate(1, 3600))
    assert client.post(f"{ROOT}/buildings", json={"name": "x"}).status_code == 429
    owner.call("PUT", "/building", 204, {"name": "x"})
    assert owner.refused("PUT", "/building", 429, {"name": "x"}) == "too_many_requests"


def test_the_disk_is_not_filled(owner: Link, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(access, "MAX_BYTES", 1)

    assert owner.refused("POST", "/entries", 503, works()) == "service_full"
    owner.call("GET", "/entries")


def test_the_database_that_does_not_answer_is_said() -> None:
    nobody = create_engine({"DATABASE_URL": "postgresql://vps@127.0.0.1:1/vps"})
    link = Link(TestClient(create_app([], create_sessions(nobody))), "mc_edit_x")

    assert link.refused("GET", "/building", 503) == "unavailable"
