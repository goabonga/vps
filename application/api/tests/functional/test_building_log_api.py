# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of the log of a building: the routes on a real PostgreSQL."""

import json
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from vps_api.building_log import access, buildings, handover, limits
from vps_api.building_log.limits import Rate
from vps_api.main import create_app
from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.building_log import Building, Entry, Expense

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

    def spend(self, key: int, cents: int, **more: Any) -> str:
        body = expense(key, cents, **more)
        identifier: str = self.call("POST", "/expenses", 201, body)["id"]
        return identifier


def expense(key: int, cents: int, **more: Any) -> dict[str, Any]:
    body = {"key": key, "cents": cents, "label": "Repair", "part": "roof"}
    return {**body, "spent_on": "2026-05-04", **more}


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


def test_a_renewed_link_closes_the_previous_one(owner: Link) -> None:
    renewed = Link(owner.client, owner.call("POST", "/building/link")["secret"])

    assert owner.refused("GET", "/building", 401) == "unknown_link"
    assert renewed.call("GET", "/building")["name"] == "12 rue Haute"


def test_the_link_of_the_co_owners_only_reads(owner: Link) -> None:
    key = owner.share(600, 400)
    identifier = owner.spend(key, 1000)
    reader = Link(owner.client, owner.call("POST", "/building/reader")["secret"])

    assert reader.call("GET", "/building")["editor"] is False
    for path in ("/shares", "/entries", "/expenses", "/years/2026", "/handover"):
        reader.call("GET", path)
    assert reader.call("GET", f"/expenses/{identifier}")["cents"] == 1000
    for method, path, body in (
        ("PUT", "/building", {"name": "x"}),
        ("DELETE", "/building", None),
        ("POST", "/building/link", None),
        ("POST", "/building/reader", None),
        ("DELETE", "/building/reader", None),
        ("PUT", "/shares", {"lots": [], "keys": []}),
        ("POST", "/entries", works()),
        ("POST", "/expenses", expense(key, 1)),
        ("POST", "/expenses/preview", expense(key, 1)),
        ("DELETE", f"/expenses/{identifier}", None),
    ):
        assert reader.refused(method, path, 403, body) == "read_only", path
    owner.call("DELETE", "/building/reader", 204)
    assert reader.refused("GET", "/building", 401) == "unknown_link"


def test_a_building_is_renamed_then_deleted_with_all_it_holds(
    owner: Link, sessions: sessionmaker[Session]
) -> None:
    owner.call("PUT", "/building", 204, {"name": "  14  rue Haute "})
    assert owner.call("GET", "/building")["name"] == "14 rue Haute"
    owner.spend(owner.share(1), 100)
    owner.call("POST", "/entries", 201, works())

    owner.call("DELETE", "/building", 204)

    owner.refused("GET", "/building", 401)
    with sessions() as session:
        for model in (Building, Entry, Expense):
            assert session.scalar(select(func.count()).select_from(model)) == 0


@pytest.mark.parametrize(
    ("days", "filled", "example", "kept"),
    [
        (3 * 365 - 2, True, False, True),
        (3 * 365 + 2, True, False, False),
        (8, False, False, False),
        (6, False, False, True),
        (8, True, True, False),
    ],
)
def test_what_nobody_uses_is_deleted(
    client: TestClient,
    sessions: sessionmaker[Session],
    days: int,
    filled: bool,
    example: bool,
    kept: bool,
) -> None:
    old = opened(client, "/example" if example else "/buildings")
    if filled and not example:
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


def test_an_expense_is_shared_and_explained(owner: Link) -> None:
    key = owner.share(187, 402, 411)
    identifier = owner.spend(key, 1001, company="Roofer", paper="Red folder")

    answer = owner.call("GET", f"/expenses/{identifier}")

    assert [part["cents"] for part in answer["parts"]] == [187, 402, 412]
    assert [part["remainder"] for part in answer["parts"]] == [187, 402, 411]
    assert [part["extra"] for part in answer["parts"]] == [False, False, True]
    assert (answer["total"], answer["left"]) == (1000, 1)
    assert (answer["company"], answer["paper"]) == ("Roofer", "Red folder")
    listed = owner.call("GET", "/expenses")
    assert [(one["id"], one["cents"]) for one in listed] == [(identifier, 1001)]


def test_shares_that_do_not_reach_their_total_share_nothing(owner: Link) -> None:
    key = owner.share(500, 498, total=1000)

    assert owner.call("GET", "/shares")["keys"][0]["sum"] == 998
    assert owner.refused("POST", "/expenses", 409, expense(key, 1)) == "wrong_total"
    unknown = expense(key + 1, 1)
    assert owner.refused("POST", "/expenses", 404, unknown) == "unknown_key"


def test_changing_the_lots_does_not_change_the_past(owner: Link) -> None:
    key = owner.share(500, 500)
    identifier = owner.spend(key, 1000)
    shares = owner.call("GET", "/shares")
    first = shares["lots"][0]
    body = {
        "lots": [{**first, "name": "Merged"}],
        "keys": [{"id": key, "name": "General", "total": 1000, "shares": [1000]}],
    }
    owner.call("PUT", "/shares", 204, body)

    before = owner.call("GET", f"/expenses/{identifier}")["parts"]
    assert [part["name"] for part in before] == ["Lot 1", "Lot 2"]
    owner.spend(key, 300)
    year = owner.call("GET", "/years/2026")
    assert [(lot["name"], lot["cents"]) for lot in year["lots"]] == [
        ("Merged", 800),
        ("Lot 2", 500),
    ]


def test_a_removed_number_is_never_given_again(owner: Link) -> None:
    owner.share(1, 1)
    numbers = {lot["id"] for lot in owner.call("GET", "/shares")["lots"]}
    owner.share(1, 1)

    assert not numbers & {lot["id"] for lot in owner.call("GET", "/shares")["lots"]}
    stale = {"lots": [{"id": min(numbers), "name": "Back"}], "keys": []}
    assert owner.refused("PUT", "/shares", 409, stale) == "changed"


def test_a_year_adds_up_by_lot_and_by_expense(owner: Link) -> None:
    key = owner.share(333, 333, 334)
    for cents in (1001, 77, -50, 123_457):
        owner.spend(key, cents)
    owner.spend(key, 999, spent_on="2025-12-31")

    year = owner.call("GET", "/years/2026")

    assert year["cents"] == 1001 + 77 - 50 + 123_457
    assert sum(lot["cents"] for lot in year["lots"]) == year["cents"]
    for one in year["expenses"]:
        assert sum(one["parts"].values()) == one["cents"]


def test_an_expense_is_deleted(owner: Link, client: TestClient) -> None:
    identifier = owner.spend(owner.share(1), 5)
    stranger = opened(client)

    assert stranger.refused("GET", f"/expenses/{identifier}", 404) == "not_found"
    assert stranger.refused("DELETE", f"/expenses/{identifier}", 404) == "not_found"
    owner.call("DELETE", f"/expenses/{identifier}", 204)
    assert owner.call("GET", "/expenses") == []


# The log.


def test_a_preview_tells_what_may_still_pay(owner: Link) -> None:
    key = owner.share(1, 1)
    ran = works(received_on=months_ago(24), guarantees=["completion", "ten_year"])
    owner.call("POST", "/entries", 201, ran)
    owner.call("POST", "/entries", 201, {**ran, "part": "facade"})
    insurance = {"kind": "contract", "part": "building", "title": "Insurance"}
    insurance["starts_on"] = months_ago(30)
    owner.call("POST", "/entries", 201, insurance)

    body = expense(key, 1001, spent_on=str(TODAY))
    preview = owner.call("POST", "/expenses/preview", body=body)

    assert [part["cents"] for part in preview["parts"]] == [501, 500]
    found = preview["coverage"]
    assert [work["title"] for work in found["works"]] == ["New roof"]
    running = [one["guarantee"] for one in found["works"][0]["guarantees"]]
    assert running == ["ten_year"]
    assert [one["title"] for one in found["contracts"]] == ["Insurance"]
    assert owner.call("GET", "/expenses") == []
    before = f"/coverage?part=roof&on={months_ago(40)}"
    assert owner.call("GET", before) == {"works": [], "contracts": []}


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


def test_the_file_makes_the_same_building_again(client: TestClient) -> None:
    first = opened(client, "/example")
    file = first.call("GET", "/handover")

    second = opened(client, "/buildings/handover", file)

    again = second.call("GET", "/handover")
    for one in (file, again):
        one["entries"].sort(key=json.dumps)
    assert again == file
    assert second.secret != first.secret
    assert first.secret not in json.dumps(file)
    assert second.call("GET", "/building")["example"] is False
    # The numbers go on after the ones of the file.
    shares = second.call("GET", "/shares")
    used = {item["id"] for item in (*shares["lots"], *shares["keys"])}
    second.share(1)
    assert not used & {lot["id"] for lot in second.call("GET", "/shares")["lots"]}


def _one_cent_more(file: Any) -> None:
    file["expenses"][0]["parts"][1]["cents"] += 1


def _moved_cent(file: Any) -> None:
    file["expenses"][0]["parts"][1]["cents"] += 1
    file["expenses"][0]["parts"][2]["cents"] -= 1


def _twice(file: Any) -> None:
    parts = file["expenses"][0]["parts"]
    parts[1]["lot"] = parts[2]["lot"]


def _no_share(file: Any) -> None:
    for part in file["expenses"][0]["parts"]:
        part["share"] = 0


@pytest.mark.parametrize("break_it", [_one_cent_more, _moved_cent, _twice, _no_share])
def test_a_file_with_wrong_sums_is_refused(client: TestClient, break_it: Any) -> None:
    file = opened(client, "/example").call("GET", "/handover")
    break_it(file)

    answer = client.post(f"{ROOT}/buildings/handover", json=file)

    assert answer.status_code == 422
    assert answer.json()["detail"]["code"] == "wrong_sum"


def test_a_full_building_fits_in_its_file(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    file = opened(client, "/example").call("GET", "/handover")
    lots = [{"id": number, "name": f"{number:0>80}"} for number in range(1, 51)]
    parts = [
        {"lot": lot["id"], "name": lot["name"], "share": 1, "cents": 20_000_000}
        for lot in lots
    ]
    one = {**file["expenses"][0], "cents": 1_000_000_000, "parts": parts}
    file["shares"] = {"lots": lots, "keys": []}
    file["expenses"] = [one] * 500
    assert len(json.dumps(file)) < handover.MAX_FILE

    full = opened(client, "/buildings/handover", file)

    key = {"name": "Equal", "total": 50, "shares": [1] * 50}
    full.call("PUT", "/shares", 204, {"lots": lots, "keys": [key]})
    number = full.call("GET", "/shares")["keys"][0]["id"]
    assert full.refused("POST", "/expenses", 409, expense(number, 1)) == "full"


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
        ("/buildings/handover", {"format": "main-courante", "version": 1}),
        ("/entries", works(part="moon")),
        ("/entries", works(received_on="0001-01-01")),
        ("/entries", works(received_on="9999-12-31")),
        ("/entries", works(guarantees=["ten_year"] * 4)),
        ("/entries", {**works(), "kind": "check", "every": 0}),
        ("/entries", {"kind": "nothing"}),
        ("/expenses", expense(1, 0)),
        ("/expenses", expense(1, 10**30)),
        ("/expenses", {**expense(1, 1), "cents": 1.5}),
        ("/expenses", {**expense(1, 1), "cents": "100"}),
        ("/expenses", {**expense(1, 1), "cents": True}),
        ("/expenses", {**expense(1, 1), "key": 10**12}),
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
    huge = b" " * (handover.MAX_FILE + 1)
    assert client.post(f"{ROOT}/buildings/handover", content=huge).status_code == 413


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


def test_the_example_tells_a_whole_story(client: TestClient) -> None:
    example = opened(client, "/example")

    assert example.call("GET", "/building")["example"] is True
    due = {item["what"] for item in example.call("GET", "/entries")["due"]}
    assert {"check", "contract_end", "leave_by", "ten_year"} <= due
    (last, *_) = example.call("GET", "/expenses")
    assert last["part"] == "roof"
    path = f"/coverage?part=roof&on={last['spent_on']}"
    assert example.call("GET", path)["works"][0]["damage_insurance"]
    assert date.fromisoformat(last["spent_on"]) == TODAY
