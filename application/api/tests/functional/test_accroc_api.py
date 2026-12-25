# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of accroc: the routes and a real PostgreSQL."""

import copy
import json
import random
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import text

import vps_api.accroc
from vps_api.accroc import store
from vps_api.accroc.limits import Limiter
from vps_api.main import create_app
from vps_bdd.engine import create_engine, create_sessions

FOLDER = Path(vps_api.accroc.__file__).parent / "demo"
BEFORE = (FOLDER / "before.yaml").read_bytes()
AFTER = (FOLDER / "after.yaml").read_bytes()

USES = {
    "uses": [
        {
            "method": "get",
            "path": "/shipments/{id}",
            "reads": ["200/status", "200/recipient/name"],
        }
    ]
}


@pytest.fixture
def client(database_url: str) -> Iterator[TestClient]:
    sessions = create_sessions(create_engine({"DATABASE_URL": database_url}))
    # An error of the server is an answer here, as it is for a client.
    with TestClient(create_app([], sessions), raise_server_exceptions=False) as client:
        client.base_url = client.base_url.join("/api/accroc/")
        yield client


def bearer(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}"}


@pytest.fixture
def owner(client: TestClient) -> TestClient:
    """The client, with the link of a new space."""
    key = client.post("spaces", json={"name": "Atelier"}).json()["key"]
    client.headers.update(bearer(key))
    return client


@pytest.fixture
def api(owner: TestClient) -> str:
    """An API with its reference and one use."""
    made = owner.post("apis", json={"name": "Zéphyrine"})
    assert made.status_code == 201
    address = f"apis/{made.json()['id']}"
    assert owner.put(f"{address}/reference", content=BEFORE).status_code == 200
    assert owner.put(f"{address}/uses", json=USES).status_code == 200
    return address


def test_the_whole_way(owner: TestClient, api: str) -> None:
    found = owner.post(f"{api}/checks", content=AFTER)

    assert found.status_code == 201
    assert (found.json()["verdict"], found.json()["breaks"]) == ("breaks", 1)
    seen = owner.get(api).json()
    assert seen["reference"]["version"] == "4.2"
    assert seen["candidate"]["version"] == "4.3"
    (line,) = seen["reports"]
    again = owner.get(f"{api}/reports/{line['id']}").json()
    assert again["content"] == found.json()["content"]
    (listed,) = owner.get("space").json()["apis"]
    assert listed["last"]["verdict"] == "breaks"


def test_the_report_follows_what_the_team_uses(owner: TestClient, api: str) -> None:
    owner.post(f"{api}/checks", content=AFTER)
    less = copy.deepcopy(USES)
    less["uses"][0]["reads"] = ["200/id"]

    seen = owner.put(f"{api}/uses", json=less).json()

    (line,) = seen["reports"]
    assert line["verdict"] == "quiet"


def test_a_new_reference_forgets_what_is_gone(owner: TestClient, api: str) -> None:
    owner.post(f"{api}/checks", content=AFTER)

    adopted = owner.post(f"{api}/adopt").json()

    assert adopted["lost"] == ["GET /shipments/{id} recipient.name"]
    assert adopted["api"]["reference"]["version"] == "4.3"
    assert adopted["api"]["candidate"] is None
    assert adopted["api"]["uses"][0]["reads"] == ["200/status"]
    assert owner.post(f"{api}/checks", content=AFTER).json()["verdict"] == "same"


def test_the_operations_and_their_fields(owner: TestClient, api: str) -> None:
    listed = owner.get(f"{api}/operations").json()

    assert listed["servers"] == ["https://api.zephyrine.example/v4"]
    assert listed["operations"][0] == {
        "method": "get",
        "path": "/shipments",
        "summary": "List the shipments",
        "deprecated": False,
    }
    where = {"method": "post", "path": "/shipments"}
    fields = owner.get(f"{api}/fields", params=where).json()
    sends = {one["address"]: one for one in fields["sends"]}
    assert sends["body/parcel/weight"]["type"] == "number"
    assert sends["body/parcel/weight"]["required"] is True
    assert sends["body/service"]["values"] == ["eco", "standard", "express"]
    assert "201/recipient/name" in {one["address"] for one in fields["reads"]}
    assert fields["partial"] is False


def test_only_what_the_description_knows_can_be_used(
    owner: TestClient, api: str
) -> None:
    wrong = {"uses": [{**USES["uses"][0], "reads": ["200/id", "200/secret"]}]}

    answer = owner.put(f"{api}/uses", json=wrong)

    assert answer.status_code == 422
    assert "GET /shipments/{id} secret" in answer.json()["detail"]["message"]


def test_a_value_that_the_description_does_not_list_is_not_kept(
    owner: TestClient, api: str
) -> None:
    use = {
        "method": "post",
        "path": "/shipments",
        "sends": ["body/service", "body/note"],
        "values": {"body/service": ["eco", "private"], "body/note": ["private"]},
    }

    seen = owner.put(f"{api}/uses", json={"uses": [use]}).json()

    assert seen["uses"][0]["values"] == {"body/service": ["eco"]}


def test_a_pipeline_sends_and_reads_nothing_else(owner: TestClient, api: str) -> None:
    token = owner.post(f"{api}/token").json()["token"]
    link = owner.headers["Authorization"]

    said = owner.post("push", content=AFTER, headers=bearer(token))
    assert said.status_code == 200
    assert said.headers["content-type"].startswith("text/plain")
    assert "BREAKS FOR YOU (1)" in said.text
    params = {"strict": "true", "json": "true"}
    strict = owner.post("push", content=AFTER, headers=bearer(token), params=params)
    assert (strict.status_code, strict.json()["verdict"]) == (409, "breaks")
    # A token opens no space, and a link is not a token.
    assert owner.get("space", headers=bearer(token)).status_code == 401
    assert (
        owner.post("push", content=AFTER, headers={"Authorization": link}).status_code
        == 401
    )
    assert owner.delete(f"{api}/token").status_code == 204
    assert owner.post("push", content=AFTER, headers=bearer(token)).status_code == 401


def test_a_space_only_sees_its_apis(owner: TestClient, api: str) -> None:
    other = owner.post("spaces", json={"name": "Voisin"}).json()["key"]
    owner.headers.update(bearer(other))

    assert owner.get("space").json()["apis"] == []
    for method, path in [
        ("GET", api),
        ("DELETE", api),
        ("GET", f"{api}/operations"),
        ("POST", f"{api}/token"),
        ("POST", f"{api}/adopt"),
        ("PUT", f"{api}/reference"),
        ("POST", f"{api}/checks"),
    ]:
        assert owner.request(method, path).status_code == 404, (method, path)


def test_without_a_link_nothing_opens(client: TestClient) -> None:
    wrong = ["", "Bearer", "Bearer x", "Bearer accroc_link_x", "Basic accroc_link_x"]
    for value in wrong:
        assert client.get("space", headers={"Authorization": value}).status_code == 401
    for _ in range(40):
        last = client.get("space", headers=bearer("accroc_link_guess"))
    assert last.status_code == 429
    assert int(last.headers["Retry-After"]) > 0


def test_the_example_opens_and_ends(client: TestClient, database_url: str) -> None:
    made = client.post("demo").json()
    headers = bearer(made["key"])

    space = client.get("space", headers=headers).json()
    assert space["demo"] is True
    (listed,) = space["apis"]
    assert (listed["last"]["breaks"], listed["last"]["checks"]) == (3, 2)

    engine = create_engine({"DATABASE_URL": database_url})
    with create_sessions(engine).begin() as session:
        session.execute(text("UPDATE accroc_space SET expires_at = now()"))
    assert client.get("space", headers=headers).status_code == 401
    client.post("spaces", json={"name": "Suivant"})
    with create_sessions(engine)() as session:
        assert session.scalar(text("SELECT count(*) FROM accroc_space")) == 1
        assert session.scalar(text("SELECT count(*) FROM accroc_description")) == 0


def test_a_space_in_use_lives_longer(owner: TestClient, database_url: str) -> None:
    engine = create_engine({"DATABASE_URL": database_url})
    with create_sessions(engine).begin() as session:
        session.execute(
            text("UPDATE accroc_space SET expires_at = now() + interval '3 days'")
        )

    owner.get("space")

    with create_sessions(engine)() as session:
        left = session.scalar(text("SELECT expires_at - now() FROM accroc_space"))
    assert left > store.KEPT - timedelta(minutes=1)


def test_a_deleted_space_leaves_nothing(
    owner: TestClient, api: str, database_url: str
) -> None:
    owner.post(f"{api}/checks", content=AFTER)

    assert owner.delete("space").status_code == 204

    assert owner.get("space").status_code == 401
    tables = ("space", "api", "description", "use", "report")
    with create_sessions(create_engine({"DATABASE_URL": database_url}))() as session:
        for name in tables:
            query = text(f"SELECT count(*) FROM accroc_{name}")  # noqa: S608
            assert session.scalar(query) == 0, name


def test_no_secret_is_kept(owner: TestClient, api: str, database_url: str) -> None:
    token = owner.post(f"{api}/token").json()["token"]
    link = owner.headers["Authorization"].removeprefix("Bearer ")

    with create_sessions(create_engine({"DATABASE_URL": database_url}))() as session:
        rows = session.execute(
            text(
                "SELECT accroc_space::text, accroc_api::text FROM accroc_space, accroc_api"
            )
        ).all()
    for secret in (link, token):
        assert secret not in str(rows)
        assert secret.encode().hex() not in str(rows)


def test_the_order_of_the_steps_is_told(owner: TestClient) -> None:
    api = f"apis/{owner.post('apis', json={'name': 'A'}).json()['id']}"

    def code(method: str, path: str, **options: Any) -> tuple[int, str]:
        answer = owner.request(method, f"{api}/{path}", **options)
        return answer.status_code, answer.json()["detail"]["code"]

    assert code("GET", "operations") == (409, "no_description")
    assert code("POST", "checks", content=AFTER) == (409, "no_description")
    owner.put(f"{api}/reference", content=BEFORE)
    assert code("POST", "checks", content=AFTER) == (409, "no_use")
    assert code("POST", "adopt") == (409, "no_description")
    assert code("GET", "reports/1") == (404, "not_found")
    assert code("PUT", "reference", content=b"swagger: '2.0'") == (422, "swagger_2")


def test_the_limits_of_a_space(owner: TestClient) -> None:
    made = [
        owner.post("apis", json={"name": f"A{n}"}).status_code
        for n in range(store.MAX_APIS + 1)
    ]

    assert made == [201] * store.MAX_APIS + [409]


def test_old_reports_are_forgotten(owner: TestClient, api: str) -> None:
    for _ in range(store.MAX_REPORTS + 2):
        last = owner.post(f"{api}/checks", content=AFTER).json()["id"]

    reports = owner.get(api).json()["reports"]
    assert len(reports) == store.MAX_REPORTS
    assert reports[0]["id"] == last


def test_a_file_that_is_too_large_is_refused(owner: TestClient, api: str) -> None:
    huge = b" " * (10 * 1024 * 1024 + 1)

    assert owner.post(f"{api}/checks", content=huge).status_code == 413
    assert owner.put(f"{api}/uses", content=huge[: 2**20 + 1]).status_code == 413


VALUES: list[Any] = [
    None,
    True,
    -1,
    10**30,
    1.5,
    "",
    "\0\ud800",
    "#/components/schemas/Shipment",
    "string",
    [],
    [None],
    ["string", 3, {}],
    {},
    {"$ref": "#/components/schemas/Shipment"},
    {"$ref": "#/paths/~1shipments"},
    {"$ref": "#"},
    {"$ref": 3},
    {"type": "object", "properties": {"id": {"type": []}}},
]


def spoiled(chance: random.Random) -> bytes:
    """The description of the example, with some of its values replaced by others."""
    tree = yaml.safe_load(AFTER)
    for _ in range(chance.randint(1, 12)):
        node = tree
        while True:
            keys = list(node) if isinstance(node, dict) else list(range(len(node)))
            key = chance.choice(keys)
            child = node[key]
            if not isinstance(child, dict | list) or not child or chance.random() < 0.1:
                node[key] = copy.deepcopy(chance.choice(VALUES))
                break
            node = child
    return json.dumps(tree, default=str).encode()


def test_a_strange_description_is_never_an_error_of_the_server(
    owner: TestClient, api: str
) -> None:
    chance = random.Random(20261224)  # noqa: S311
    app: Any = owner.app
    accepted = 0
    for number in range(150):
        # The limits of requests are tested above.
        app.state.limiter = Limiter()
        body = spoiled(chance)
        for path in ("checks", "adopt" if number % 10 == 0 else "checks"):
            answer = owner.post(f"{api}/{path}", content=body)
            assert answer.status_code in {200, 201, 409, 422}, body
            accepted += answer.status_code < 300
        if number % 10 == 0:
            for one in owner.get(f"{api}/operations").json()["operations"]:
                where = {"method": one["method"], "path": one["path"]}
                fields = owner.get(f"{api}/fields", params=where)
                assert fields.status_code in {200, 404, 422}, body
            owner.put(f"{api}/reference", content=BEFORE)
            owner.put(f"{api}/uses", json=USES)
    assert accepted > 100


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"[]",
        b"{",
        b'{"name": null}',
        b'{"name": "\\u0000"}',
        b'{"name": "\\ud800"}',
        b'{"name": "a\\u202eb"}',
        b'{"name": "' + b"a" * 81 + b'"}',
        b'{"name": "   "}',
    ],
)
def test_a_strange_name_is_refused(owner: TestClient, body: bytes) -> None:
    answer = owner.post("apis", content=body)

    assert answer.status_code == 422
    assert b"202e" not in answer.content


@pytest.mark.parametrize(
    "use",
    [
        {"method": "get", "path": "/shipments", "reads": ["\0"]},
        {"method": "get", "path": "/shipments", "reads": ["200/" + "*/" * 900]},
        {"method": "get", "path": "\ud800"},
        {"method": "GET ", "path": "/shipments"},
        {"method": "get", "path": "/shipments", "reads": [1]},
        {"method": "get", "path": "/shipments", "reads": ["200/id"] * 401},
        {"method": "get", "path": "/shipments", "values": {"a": [[]]}},
    ],
)
def test_a_strange_use_is_refused(owner: TestClient, api: str, use: Any) -> None:
    body = json.dumps({"uses": [use]})

    assert owner.put(f"{api}/uses", content=body).status_code == 422
