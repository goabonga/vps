# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of the plans: the api in process, and a real PostgreSQL."""

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from vps_api.main import create_app
from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.rebours import CropPlan

FARM = {
    "name": "Trois Sillons farm",
    "first": "2027-05-03",
    "last": "2027-11-22",
    "baskets": 40,
    "beds": 10,
    "bed_metres": 30,
}
LETTUCE = {
    "id": "a",
    "crop": "lettuce",
    "portion": 300,
    "first": "2027-07-05",
    "last": "2027-07-26",
}


@pytest.fixture
def sessions(database_url: str) -> sessionmaker[Session]:
    return create_sessions(create_engine({"DATABASE_URL": database_url}))


@pytest.fixture
def client(sessions: sessionmaker[Session]) -> Iterator[TestClient]:
    with TestClient(create_app([], sessions), raise_server_exceptions=False) as client:
        yield client


def opened(client: TestClient) -> tuple[dict[str, str], dict[str, Any]]:
    """The header of a new plan, and the plan."""
    answer = client.post("/api/rebours/plans", json=FARM)
    assert answer.status_code == 201, answer.text
    body = answer.json()
    return {"Authorization": f"Bearer {body.pop('secret')}"}, body


def test_a_plan_is_created_filled_and_read_again(client: TestClient) -> None:
    key, made = opened(client)
    assert made["revision"] == 1
    assert made["result"]["plantings"] == []

    plan = {**made["plan"], "lines": [LETTUCE]}
    saved = client.put(
        "/api/rebours/plan", headers=key, json={"revision": 1, "plan": plan}
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["revision"] == 2
    assert [one["plant"] for one in saved.json()["result"]["plantings"]] == [
        "2027-05-03",
        "2027-05-17",
    ]
    assert client.get("/api/rebours/plan", headers=key).json() == saved.json()


def test_two_pages_do_not_erase_each_other(client: TestClient) -> None:
    key, made = opened(client)
    first = {**made["plan"], "lines": [LETTUCE]}

    for plan, status in ((first, 200), (made["plan"], 409)):
        body = {"revision": 1, "plan": plan}
        answer = client.put("/api/rebours/plan", headers=key, json=body)
        assert answer.status_code == status
    assert answer.json()["detail"]["code"] == "changed"
    kept = client.get("/api/rebours/plan", headers=key).json()["plan"]
    assert len(kept["lines"]) == 1


def test_the_database_only_knows_the_hash_of_the_secret(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    key, _ = opened(client)
    secret = key["Authorization"].removeprefix("Bearer ")

    assert secret.startswith("rebours_key_")
    with sessions() as session:
        kept = session.scalars(select(CropPlan)).one()
        assert len(kept.secret_hash) == 32
        assert secret not in str(vars(kept))


def test_a_plan_is_deleted_at_once(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    key, _ = opened(client)

    assert client.delete("/api/rebours/plan", headers=key).status_code == 204
    assert client.get("/api/rebours/plan", headers=key).status_code == 401
    with sessions() as session:
        assert session.scalars(select(CropPlan)).all() == []


def test_a_plan_that_nobody_opens_leaves(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    key, _ = opened(client)
    old = datetime.now(UTC) - timedelta(days=402)
    with sessions.begin() as session:
        session.execute(update(CropPlan).values(used_at=old))

    assert client.get("/api/rebours/plan", headers=key).status_code == 401
    opened(client)
    with sessions() as session:
        assert len(session.scalars(select(CropPlan)).all()) == 1


def test_a_plan_that_is_opened_stays(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    key, made = opened(client)
    old = datetime.now(UTC) - timedelta(days=300)
    with sessions.begin() as session:
        session.execute(update(CropPlan).values(used_at=old))

    answer = client.get("/api/rebours/plan", headers=key).json()
    assert answer["deleted_on"] == made["deleted_on"]


@pytest.mark.parametrize(
    "header",
    ["", "Bearer", "Bearer x", "Basic rebours_key_x", "Bearer rebours_key_" + "a" * 43],
)
def test_a_wrong_link_opens_nothing(client: TestClient, header: str) -> None:
    answer = client.get("/api/rebours/plan", headers={"Authorization": header})

    assert answer.status_code == 401
    assert answer.json()["detail"]["code"] == "unknown_link"


def test_guessing_and_creating_are_limited(client: TestClient) -> None:
    guesses = [client.get("/api/rebours/plan").status_code for _ in range(31)]
    assert guesses == [401] * 30 + [429]
    created = [
        client.post("/api/rebours/plans", json=FARM).status_code for _ in range(31)
    ]
    assert created == [201] * 30 + [429]


HOSTILE: list[Any] = [
    None,
    [],
    "",
    -1,
    0,
    1e308,
    2**63,
    True,
    "\u0000",
    "\ud800",
    "' OR 1=1 --",
    "9999-12-31",
    "0001-01-01",
    "2027-05-03T00:00:00Z",
    {"a": 1},
    "a" * 5000,
    [[[]]],
]


def test_nothing_that_is_sent_breaks_it(client: TestClient) -> None:
    """Each value of a whole plan, replaced by each hostile one."""
    key, made = opened(client)
    key["Content-Type"] = "application/json"
    late = {"kind": "late", "id": "c", "line": "a", "rank": 1, "weeks": 2}
    resow = {"kind": "resow", "id": "d", "line": "a", "quarters": 2}
    dated = [{**one, "planned": "2027-05-03"} for one in (late, resow)]
    custom = {"days": 50, "start": "03-01"}
    whole = {
        **made["plan"],
        "lines": [{**LETTUCE, "custom": custom}],
        "changes": dated,
        "now": "2027-06-07",
    }
    revision = 1
    for path in list(paths(whole)):
        for value in HOSTILE:
            plan = replaced(whole, path, value)
            # As a client would that does not check anything.
            body = {"revision": revision, "plan": plan}
            answer = client.put(
                "/api/rebours/plan", headers=key, content=json.dumps(body)
            )
            assert answer.status_code in (200, 422), (path, value, answer.text)
            revision += answer.status_code == 200


def paths(value: Any, here: tuple[Any, ...] = ()) -> Iterator[tuple[Any, ...]]:
    yield here
    if isinstance(value, dict | list):
        keys = value if isinstance(value, dict) else range(len(value))
        for key in keys:
            yield from paths(value[key], (*here, key))


def replaced(value: Any, path: tuple[Any, ...], by: Any) -> Any:
    if not path:
        return by
    copy = value.copy()
    copy[path[0]] = replaced(value[path[0]], path[1:], by)
    return copy


def test_a_promise_without_measure_is_refused_and_not_kept(client: TestClient) -> None:
    """30 vegetables for 500 baskets during a year, planted again each week."""
    key, made = opened(client)
    farm = {
        **made["plan"]["farm"],
        **{"last": "2028-05-01", "baskets": 500, "beds": 100, "tunnel_beds": 40},
    }
    lines = [
        {
            **{"id": f"l{rank}", "crop": "radish", "portion": 5000},
            **{"first": "2027-05-03", "last": "2028-05-01", "tunnel": rank % 2 == 0},
            "custom": {"hold": 1, "start": "01-01", "end": "12-31"},
        }
        for rank in range(30)
    ]
    body = {"revision": 1, "plan": {"farm": farm, "lines": lines}}
    answer = client.put("/api/rebours/plan", headers=key, json=body)

    assert answer.status_code == 422
    assert answer.json()["detail"]["code"] == "promise_too_large"
    assert client.get("/api/rebours/plan", headers=key).json()["revision"] == 1


def test_the_example_opens_at_once(client: TestClient) -> None:
    body = client.post("/api/rebours/plans/example").json()
    key = {"Authorization": f"Bearer {body['secret']}"}

    assert len(body["plan"]["lines"]) == 14
    assert client.get("/api/rebours/plan", headers=key).status_code == 200


def test_the_vegetables_come_with_their_sources(client: TestClient) -> None:
    crops = client.get("/api/rebours/crops", params={"last_frost": "04-10"}).json()
    [carrot] = [one for one in crops if one["id"] == "carrot"]

    assert carrot["yield_source"] == "eurostat"
    assert carrot["days_range"] == [74, 108]
    assert carrot["window"] == ["03-10", "08-15"]
    assert client.get("/api/rebours/crops?last_frost=x").status_code == 422
