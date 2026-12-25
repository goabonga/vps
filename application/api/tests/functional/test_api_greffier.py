# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: the register over a real PostgreSQL, with rounds of the worker."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vps_api.greffier.limits import CALLS
from vps_api.main import create_app
from vps_bdd.engine import create_engine, create_sessions
from vps_run.greffier.git import Reading
from vps_run.greffier.note import SigningKey
from vps_run.greffier.register import write_round

A, B, C = "a" * 40, "b" * 40, "c" * 40
START = datetime(2026, 1, 1, tzinfo=UTC)
CHECKOUT = "/actions/actions/checkout"
Write = Callable[..., None]


@pytest.fixture
def client(database_url: str) -> TestClient:
    sessions = create_sessions(create_engine({"DATABASE_URL": database_url}))
    client = TestClient(create_app(["https://page.test"], sessions))
    client.base_url = client.base_url.join("/api/greffier")
    return client


@pytest.fixture
def write(database_url: str) -> Write:
    """Writes the round of an hour of January 1st."""
    sessions = create_sessions(create_engine({"DATABASE_URL": database_url}))
    key = SigningKey.generate("test/log")

    def write(hour: int, checkout: dict[str, str], failure: str = "") -> None:
        at = START + timedelta(hours=hour)
        other = Reading("Owner/Other", at, {"v2": A})
        readings = [Reading("actions/checkout", at, checkout, failure), other]
        with sessions.begin() as session:
            write_round(session, readings, at, at, key)

    return write


@pytest.fixture
def history(write: Write) -> None:
    """v1 moves at 2 o'clock, v1.0.0 at 4 after a failure at 3; v1.0.1 is deleted at 5."""
    write(0, {"v1": A, "v1.0.0": A})
    write(1, {"v1": A, "v1.0.0": A})
    write(2, {"v1": B, "v1.0.0": A, "v1.0.1": B})
    write(3, {}, "http 500")
    write(4, {"v1": B, "v1.0.0": C, "v1.0.1": B, "v1.0.10": B})
    write(5, {"v1": B, "v1.0.0": C, "v1.0.10": B})


def get(client: TestClient, path: str, **parameters: Any) -> Any:
    response = client.get(path, params=parameters)
    assert response.status_code == 200, response.text
    return response.json()


def test_an_empty_register_says_so(client: TestClient) -> None:
    summary = get(client, "")

    assert (summary["log"], summary["last_round"], summary["actions"]) == (None,) * 2 + (0,)  # fmt: skip
    assert get(client, "/actions") == get(client, "/movements") == []
    assert client.get("/feed.atom").status_code == 200
    assert client.get("/log/checkpoint").status_code == 404
    assert client.get("/log/entries/0").status_code == 404


@pytest.mark.usefixtures("history")
def test_the_summary_counts_what_is_followed(client: TestClient) -> None:
    summary = get(client, "")

    assert summary["actions"] == 2
    assert summary["tags"] == 4
    assert summary["movements"] == {"exact": 2, "floating": 1, "other": 0}
    assert summary["log"]["name"] == "test/log"
    assert not summary["log"]["temporary"]
    assert summary["last_round"]["failed"] == []
    assert [found["failed"] for found in get(client, "/rounds", count=3)] == [
        *([], []),
        ["actions/checkout"],
    ]


@pytest.mark.usefixtures("history")
def test_an_action_is_found_whatever_its_capitals(client: TestClient) -> None:
    names = [action["name"] for action in get(client, "/actions")]
    assert names == ["actions/checkout", "Owner/Other"]

    action = get(client, "/actions/ACTIONS/Checkout")
    assert action["name"] == "actions/checkout"
    assert (action["exact_movements"], action["floating_movements"]) == (2, 1)
    assert client.get("/actions/owner/unknown").status_code == 404


@pytest.mark.usefixtures("history")
def test_the_tags_are_sorted_as_versions(client: TestClient) -> None:
    page = get(client, f"{CHECKOUT}/tags")
    names = [tag["name"] for tag in page["tags"]]
    assert names == ["v1.0.10", "v1.0.1", "v1.0.0", "v1"]

    assert get(client, f"{CHECKOUT}/tags", start=1, count=1)["total"] == 4
    assert get(client, f"{CHECKOUT}/tags", kind="floating")["total"] == 1
    assert get(client, f"{CHECKOUT}/tags", q="0.1")["total"] == 2
    assert get(client, f"{CHECKOUT}/tags", q="%")["total"] == 0


@pytest.mark.usefixtures("history")
def test_a_floating_tag_gives_the_exact_versions_to_pin(client: TestClient) -> None:
    found = get(client, f"{CHECKOUT}/lookup", reference="v1")

    assert found["tag"]["commit"] == B
    assert found["tag"]["kind"] == "floating"
    assert found["versions"] == ["v1.0.10"]
    assert [event["event"] for event in found["events"]] == ["moved", "first"]


@pytest.mark.usefixtures("history")
def test_a_commit_gives_the_tags_that_pointed_to_it(client: TestClient) -> None:
    found = get(client, f"{CHECKOUT}/lookup", reference=A)
    assert found["tag"] is None
    assert found["versions"] == []
    assert found["commit_tags"] == ["v1.0.0", "v1"]

    unknown = get(client, f"{CHECKOUT}/lookup", reference="main")
    assert unknown["tag"] is None
    assert unknown["similar"] is None
    assert unknown["commit_tags"] == []


@pytest.mark.usefixtures("history")
def test_a_tag_that_lost_its_v_is_told(client: TestClient) -> None:
    similar = [
        get(client, f"{CHECKOUT}/lookup", reference=reference)["similar"]
        for reference in ("1.0.0", "v1.0.0", "vv1.0.0", "1.0.1", "2")
    ]

    # v1.0.1 is deleted.
    assert similar == ["v1.0.0", None, "v1.0.0", None, None]


@pytest.mark.usefixtures("history")
@pytest.mark.parametrize(
    ("tag", "time", "status", "commit"),
    [
        ("v1", "00:30", "certain", A),
        ("v1", "01:00", "certain", A),
        ("v1", "01:30", "between", A),
        ("v1", "02:00", "certain", B),
        # Nothing was read at 3.
        *(("v1.0.0", "02:30", "between", A), ("v1.0.0", "03:59", "between", A)),
        ("v1.0.1", "05:00", "certain", None),
        ("v1", "05:01", "unread", B),
    ],
)
def test_what_a_tag_pointed_to_at_a_date(
    client: TestClient, tag: str, time: str, status: str, commit: str | None
) -> None:
    date = f"2026-01-01T{time}:00Z"

    past = get(client, f"{CHECKOUT}/at", tag=tag, date=date)

    assert (past["status"], past["commit"]) == (status, commit)


@pytest.mark.usefixtures("history")
@pytest.mark.parametrize(
    ("date", "status"),
    [
        ("2025-12-31T23:59:59Z", 404),
        ("2999-01-01T00:00:00Z", 422),
        # Without a time zone, it would not say when.
        ("2026-01-01T01:00:00", 422),
        ("yesterday", 422),
    ],
)
def test_a_date_that_has_no_answer(client: TestClient, date: str, status: int) -> None:
    parameters = {"tag": "v1", "date": date}

    assert client.get(f"{CHECKOUT}/at", params=parameters).status_code == status


@pytest.mark.usefixtures("history")
def test_the_movements_are_read_page_after_page(client: TestClient) -> None:
    every = get(client, "/movements")
    assert [(event["event"], event["tag"]) for event in every] == [
        *(("deleted", "v1.0.1"), ("moved", "v1.0.0"), ("moved", "v1")),
    ]

    assert get(client, "/movements", before=every[0]["position"]) == every[1:]
    assert get(client, "/movements", kind="floating") == every[2:]
    assert get(client, "/movements", action="actions/checkout", count=1) == every[:1]
    assert get(client, "/movements", action="owner/other") == []
    assert client.get("/movements", params={"action": "a/b"}).status_code == 404
    feed = client.get("/feed.atom", params={"kind": "exact"})
    assert feed.headers["content-type"] == "application/atom+xml"
    assert feed.text.count("<entry>") == 2
    assert "https://page.test/#/actions/actions/checkout" in feed.text


@pytest.mark.usefixtures("history")
def test_the_badge_of_a_tag(client: TestClient) -> None:
    response = client.get(f"{CHECKOUT}/badge.svg", params={"tag": "v1.0.0"})

    assert response.headers["content-type"] == "image/svg+xml"
    assert "v1.0.0: moved 2026-01-01" in response.text
    unknown = client.get(f"{CHECKOUT}/badge.svg", params={"tag": "v9"})
    assert unknown.status_code == 404


@pytest.mark.usefixtures("history")
def test_the_tiles_that_are_not_there_are_not_found(client: TestClient) -> None:
    size = get(client, "")["log"]["size"]

    assert client.get(f"/log/tile/0/000.p/{size}").content[:32]
    assert len(client.get(f"/log/tile/0/000.p/{size}").content) == size * 32
    for path in ("0/000", f"0/000.p/{size + 1}", "1/000.p/1", "entries/000", "0/x"):
        assert client.get(f"/log/tile/{path}").status_code == 404
    assert client.get(f"/log/entries/{size}").status_code == 404
    assert client.get("/log/tile/64/000").status_code == 422


def test_a_visitor_cannot_call_without_end(client: TestClient) -> None:
    # Twice as many: a new minute may start meanwhile.
    responses = [client.get("/actions/a/b") for _ in range(2 * CALLS + 1)]

    assert {response.status_code for response in responses} == {404, 429}
    assert [response.status_code for response in responses[:CALLS]] == [404] * CALLS


@pytest.mark.usefixtures("history")
@pytest.mark.parametrize(
    "path",
    [
        "/actions/a%00/b",
        "/actions/a/b%00",
        f"{CHECKOUT}/tags?q=%00",
        f"{CHECKOUT}/history?tag=v%00",
        f"{CHECKOUT}/lookup?reference=%00",
        "/movements?action=%00",
    ],
)
def test_a_text_that_the_database_refuses_is_an_error_of_the_caller(
    client: TestClient, path: str
) -> None:
    assert client.get(path).status_code == 422
