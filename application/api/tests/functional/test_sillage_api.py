# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of sillage: the api and a real PostgreSQL. The tests play the worker."""

import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from vps_api.main import create_app
from vps_api.sillage import routes
from vps_api.sillage.limits import MAX_REQUEST, Rate
from vps_api.sillage.sbom import MAX_BYTES
from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.sillage import (
    Advisory,
    Component,
    Decision,
    Match,
    Product,
    Run,
    Space,
    Version,
    VersionComponent,
)

LODASH, AXIOS = "pkg:npm/lodash@4.17.15", "pkg:npm/axios@0.21.1"


def sbom(*purls: str) -> bytes:
    components = [{"type": "library", "name": purl, "purl": purl} for purl in purls]
    document = {"bomFormat": "CycloneDX", "specVersion": "1.6"}
    return json.dumps({**document, "components": components}).encode()


class Vendor:
    """Somebody with the link of a space."""

    def __init__(self, client: TestClient, name: str = "Vendor") -> None:
        self.http = client
        answer = client.post("/api/sillage/spaces", json={"name": name})
        assert answer.status_code == 201, answer.text
        self.key: str = answer.json()["key"]

    def call(
        self, method: str, path: str, status: int = 200, **options: Any
    ) -> httpx.Response:
        answer: httpx.Response = self.http.request(
            method,
            f"/api/sillage{path}",
            headers={"Authorization": f"Bearer {self.key}"},
            **options,
        )
        assert answer.status_code == status, answer.text
        return answer

    def product(self, name: str = "Product", *prefixes: str) -> str:
        body = {"name": name, "private_prefixes": prefixes}
        identifier: str = self.call("POST", "/products", 201, json=body).json()["id"]
        return identifier

    def send(self, product: str, name: str, *purls: str, **details: Any) -> str:
        path = f"/products/{product}/versions/{name}"
        answer = self.call("PUT", path, content=sbom(*purls), params=details)
        identifier: str = answer.json()["id"]
        return identifier

    def version(self, identifier: str) -> Any:
        return self.call("GET", f"/versions/{identifier}").json()

    def versions(self) -> Any:
        space = self.call("GET", "/space").json()
        return {
            one["name"]: one for item in space["products"] for one in item["versions"]
        }


class Worker:
    """What the worker writes."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self.sessions = sessions

    def advisory(self, identifier: str, *aliases: str, **more: Any) -> None:
        values: dict[str, Any] = {
            "source": "GitHub Advisory Database",
            "licence": "CC-BY-4.0",
            "summary": f"summary of {identifier}",
            "severity": "high",
            "severity_origin": "source",
            "vector": "",
            "modified": "",
            "fixed": {"npm/lodash": ["4.17.21"]},
        }
        with self.sessions.begin() as session:
            session.add(
                Advisory(id=identifier, aliases=list(aliases), **{**values, **more})
            )

    def check(
        self,
        found: dict[str, list[str]] | None = None,
        at: datetime | None = None,
    ) -> None:
        now = at or datetime.now(UTC)
        with self.sessions.begin() as session:
            for purl, advisories in (found or {}).items():
                component = session.scalars(
                    select(Component).where(Component.purl == purl)
                ).one()
                for advisory in advisories:
                    session.add(
                        Match(
                            component_id=component.id,
                            advisory_id=advisory,
                            found_at=now,
                        )
                    )
            session.execute(update(Component).values(checked_at=now))
            waiting = Version.first_checked_at.is_(None)
            session.execute(update(Version).values(check_requested_at=None))
            session.execute(update(Version).where(waiting).values(first_checked_at=now))
            session.add(Run(finished_at=now, components=1, requests=1, error=""))


@pytest.fixture
def sessions(database_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine({"DATABASE_URL": database_url})
    yield create_sessions(engine)
    engine.dispose()


@pytest.fixture
def client(sessions: sessionmaker[Session]) -> Iterator[TestClient]:
    with TestClient(create_app(["http://page.test"], sessions)) as client:
        yield client


@pytest.fixture
def vendor(client: TestClient) -> Vendor:
    return Vendor(client)


@pytest.fixture
def worker(sessions: sessionmaker[Session]) -> Worker:
    return Worker(sessions)


def test_from_a_file_to_a_decision(vendor: Vendor, worker: Worker) -> None:
    product = vendor.product()
    version = vendor.send(
        product,
        "1.0",
        LODASH,
        AXIOS,
        "pkg:deb/debian/openssl@3",
        shipped_on="2020-01-01",
        customers=12,
    )

    before = vendor.version(version)
    assert before["waiting"]
    assert before["checked_at"] is None
    assert before["findings"] == []
    assert before["skipped"] == [
        {"name": "debian/openssl", "version": "3", "reason": "not_covered"}
    ]

    old = datetime(2019, 7, 1, tzinfo=UTC)
    worker.advisory("GHSA-1", "CVE-2019-1", published=old, severity="critical")
    worker.advisory("GHSA-2", published=datetime(2021, 2, 3, tzinfo=UTC))
    worker.check({LODASH: ["GHSA-1", "GHSA-2"]})

    after = vendor.version(version)
    assert not after["waiting"]
    assert after["checked_at"]
    assert after["customers"] == 12
    assert after["open"] == {"critical": 1, "high": 1}
    assert after["known_at_shipping"] == 1
    assert after["months"] == [
        {"month": "2021-02", "severity": "high", "count": 1, "open": 1}
    ]
    first, second = after["findings"]
    assert (first["key"], first["later"]) == ("CVE-2019-1", False)
    assert (second["key"], second["later"]) == ("GHSA-2", True)
    assert first["severity"]["source"] == "GitHub Advisory Database"
    assert first["sources"][0]["licence"] == "CC-BY-4.0"
    assert first["components"] == [
        {
            "ecosystem": "npm",
            "package": "lodash",
            "version": "4.17.15",
            "fixed": ["4.17.21"],
        }
    ]

    decision = {"versions": [version], "vulnerabilities": ["GHSA-1"]}
    vendor.call("POST", "/decisions", 201, json={**decision, "status": "investigating"})
    explained = {
        "status": "not_affected",
        "justification": "code_not_reachable",
        "detail": "never  called",
        "author": "team",
    }
    vendor.call("POST", "/decisions", 201, json={**decision, **explained})

    decided = vendor.version(version)
    history = decided["findings"][0]["history"]
    assert [one["status"] for one in history] == ["not_affected", "investigating"]
    assert history[0]["detail"] == "never called"
    assert decided["open"] == {"high": 1}

    vex = vendor.call("GET", f"/versions/{version}/vex").json()
    assert vex["metadata"]["component"]["version"] == "1.0"
    first, second = vex["vulnerabilities"]
    assert first["id"] == "CVE-2019-1"
    assert first["analysis"]["state"] == "not_affected"
    assert first["analysis"]["justification"] == "code_not_reachable"
    assert first["affects"] == [{"ref": LODASH}]
    # Nothing was decided: the document does not say anything.
    assert "analysis" not in second


def test_what_changed_is_not_what_was_there(vendor: Vendor, worker: Worker) -> None:
    product = vendor.product()
    old = vendor.send(product, "1.0", LODASH, customers=3)
    now = datetime.now(UTC)
    for name in ("GHSA-1", "GHSA-2", "GHSA-3"):
        worker.advisory(name)
    worker.check({LODASH: ["GHSA-1", "GHSA-3"]}, now - timedelta(days=2))
    assert vendor.call("GET", "/changes").json() == []

    worker.check({LODASH: ["GHSA-2"]}, now)
    new = vendor.send(product, "2.0", LODASH)
    worker.check()
    with worker.sessions.begin() as session:
        session.execute(
            update(Advisory)
            .where(Advisory.id == "GHSA-1")
            .values(
                severity="critical",
                previous_severity="high",
                severity_changed_at=now - timedelta(hours=1),
            )
        )
        session.execute(
            update(Match)
            .where(Match.advisory_id == "GHSA-3")
            .values(gone_at=now - timedelta(hours=2))
        )

    changes = vendor.call("GET", "/changes", params={"days": 1}).json()

    assert [(one["kind"], one["key"]) for one in changes] == [
        ("new", "GHSA-2"),
        ("severity", "GHSA-1"),
        ("withdrawn", "GHSA-3"),
    ]
    # The version 2.0 came after: this is where it starts.
    assert [one["name"] for one in changes[0]["versions"]] == ["1.0"]
    assert changes[1]["previous"] == "high"
    assert vendor.version(old)["found"] == vendor.version(new)["found"] == 2


def test_a_file_sent_again_replaces_the_previous_one(
    vendor: Vendor, worker: Worker
) -> None:
    product = vendor.product()
    first = vendor.send(product, "1.0", LODASH, AXIOS, shipped_on="2024-05-06")
    worker.check()

    assert vendor.send(product, "1.0", LODASH, AXIOS) == first
    same = vendor.version(first)
    assert not same["waiting"]
    assert same["shipped_on"] == "2024-05-06"

    vendor.send(product, "1.0", LODASH)
    other = vendor.version(first)
    assert other["waiting"]
    assert other["components"] == 1


def test_a_private_package_is_kept_aside(vendor: Vendor, worker: Worker) -> None:
    product = vendor.product("Product", "@acme/")
    version = vendor.send(product, "1.0", LODASH, "pkg:npm/%40acme/secret@1")

    assert vendor.version(version)["skipped"][0]["reason"] == "private"
    with worker.sessions() as session:
        assert session.scalars(select(Component.purl)).all() == [LODASH]


def test_a_token_only_sends_a_version(vendor: Vendor, client: TestClient) -> None:
    product = vendor.product()
    tokens = f"/products/{product}/tokens"
    token = vendor.call("POST", tokens, 201, json={"name": "ci"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    sent = client.put("/api/sillage/push/2.4.1", headers=headers, content=sbom(LODASH))

    assert sent.status_code == 200, sent.text
    assert sent.json()["product"] == "Product"
    assert sent.json()["components"] == 1
    assert list(vendor.versions()) == ["2.4.1"]
    assert client.get("/api/sillage/space", headers=headers).status_code == 401
    (listed,) = vendor.call("GET", tokens).json()
    assert listed["used_at"]
    assert token not in json.dumps(listed)

    vendor.call("DELETE", f"{tokens}/{listed['id']}", 204)
    again = client.put("/api/sillage/push/3", headers=headers, content=sbom(LODASH))
    assert again.status_code == 401


def test_a_space_is_closed_to_the_others(vendor: Vendor, client: TestClient) -> None:
    product = vendor.product()
    version = vendor.send(product, "1.0", LODASH)
    other = Vendor(client, "Other")

    for method, path in [
        ("GET", f"/versions/{version}"),
        ("GET", f"/versions/{version}/vex"),
        ("DELETE", f"/versions/{version}"),
        ("DELETE", f"/products/{product}"),
        ("POST", f"/products/{product}/check"),
        ("GET", f"/products/{product}/tokens"),
    ]:
        other.call(method, path, 404)
    other.call("PUT", f"/products/{product}/versions/1.0", 404, content=sbom(LODASH))
    body = {"versions": [version], "vulnerabilities": ["x"], "status": "affected"}
    other.call("POST", "/decisions", 404, json=body)
    for header in ("", "Bearer", "Bearer x", f"Basic {vendor.key}"):
        answer = client.get("/api/sillage/space", headers={"Authorization": header})
        assert answer.status_code == 401


def test_a_renewed_link_closes_the_previous_one(vendor: Vendor) -> None:
    vendor.product()
    old = vendor.key
    vendor.key = vendor.call("POST", "/space/key").json()["key"]

    assert vendor.call("GET", "/space").json()["products"]
    vendor.key = old
    vendor.call("GET", "/space", 401)


def test_a_deleted_space_leaves_nothing(vendor: Vendor, worker: Worker) -> None:
    version = vendor.send(vendor.product(), "1.0", LODASH)
    worker.advisory("GHSA-1")
    worker.check({LODASH: ["GHSA-1"]})
    body = {"versions": [version], "vulnerabilities": ["GHSA-1"], "status": "affected"}
    vendor.call("POST", "/decisions", 201, json=body)

    vendor.call("DELETE", "/space", 204)

    vendor.call("GET", "/space", 401)
    with worker.sessions() as session:
        for table in (Space, Product, Version, VersionComponent, Decision):
            count = session.scalar(select(func.count()).select_from(table))
            assert count == 0, table.__name__


def test_a_refused_text_is_not_sent_back(vendor: Vendor) -> None:
    # Half of a character: valid in JSON, impossible to write in an answer.
    answer = vendor.http.patch(
        "/api/sillage/space",
        content=b'{"name": "a\\ud83d"}',
        headers={
            "Authorization": f"Bearer {vendor.key}",
            "Content-Type": "application/json",
        },
    )

    assert answer.status_code == 422
    (problem,) = answer.json()["detail"]
    assert problem["loc"] == ["body", "name"]
    assert "input" not in problem


def test_the_secrets_are_not_kept(
    vendor: Vendor, worker: Worker, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    vendor.call("GET", "/space")

    with worker.sessions() as session:
        (kept,) = session.scalars(select(Space.secret_hash)).all()
    assert len(kept) == 32
    assert vendor.key.encode() not in kept
    assert vendor.key not in caplog.text


def test_the_example_is_said_to_be_one(vendor: Vendor) -> None:
    product = vendor.call("POST", "/demo", 201).json()

    assert product["demo"]
    assert set(vendor.versions()) == {"1.0", "1.4", "2.0"}
    vendor.call("POST", "/demo", 409)


@pytest.mark.parametrize(
    ("content", "status", "code"),
    [
        (b"nothing", 422, "invalid_json"),
        (b"{}", 422, "unknown_format"),
        (b"[" * 100_000, 422, "invalid_json"),
        (b" " * (MAX_BYTES + 1), 413, "too_large"),
    ],
)
def test_a_bad_file_is_refused(
    vendor: Vendor, content: bytes, status: int, code: str
) -> None:
    path = f"/products/{vendor.product()}/versions/1.0"

    answer = vendor.call("PUT", path, status, content=content)

    assert answer.json()["detail"]["code"] == code
    assert vendor.versions() == {}


@pytest.mark.parametrize("name", ["..", "a b", "%0a", "-1", "é", "a" * 65])
def test_a_bad_version_name_is_refused(vendor: Vendor, name: str) -> None:
    path = f"/api/sillage/products/{vendor.product()}/versions/{name}"
    headers = {"Authorization": f"Bearer {vendor.key}"}

    answer = vendor.http.put(path, headers=headers, content=sbom(LODASH))

    assert answer.status_code in (404, 405, 422)
    assert vendor.versions() == {}


@pytest.mark.parametrize(
    "body",
    [
        {"status": "not_affected"},
        {"status": "not_affected", "justification": "code_not_present"},
        {"status": "not_affected", "justification": "because", "detail": "x"},
        {"status": "affected", "justification": "code_not_present"},
        {"status": "fixed"},
        {"status": "affected", "fixed_in": "2"},
        {"status": "affected", "detail": "x" * 1001},
        {"status": "affected", "detail": "\u202e"},
        {"status": "solved"},
        {"status": "affected", "versions": []},
    ],
)
def test_a_decision_must_be_explained(vendor: Vendor, body: dict[str, Any]) -> None:
    version = vendor.send(vendor.product(), "1.0", LODASH)
    decision = {"versions": [version], "vulnerabilities": ["GHSA-1"], **body}

    vendor.call("POST", "/decisions", 422, json=decision)


def test_a_decision_needs_a_vulnerability_of_the_version(vendor: Vendor) -> None:
    version = vendor.send(vendor.product(), "1.0", LODASH)
    body = {"versions": [version], "vulnerabilities": ["GHSA-1"], "status": "affected"}

    answer = vendor.call("POST", "/decisions", 404, json=body)

    assert answer.json()["detail"]["code"] == "unknown_vulnerability"


def test_one_decision_answers_for_several_vulnerabilities(
    vendor: Vendor, worker: Worker
) -> None:
    product = vendor.product()
    first = vendor.send(product, "1.0", LODASH, AXIOS)
    second = vendor.send(product, "2.0", AXIOS)
    for name in ("GHSA-1", "GHSA-2"):
        worker.advisory(name)
    worker.check({LODASH: ["GHSA-1"], AXIOS: ["GHSA-2"]})

    body = {
        "versions": [first, second],
        "vulnerabilities": ["GHSA-1", "GHSA-2"],
        "status": "fixed",
        "fixed_in": "3.0",
    }
    answer = vendor.call("POST", "/decisions", 201, json=body)

    # The version 2.0 does not have the first one.
    assert answer.json() == {"decisions": 3}
    assert vendor.version(first)["open"] == vendor.version(second)["open"] == {}


def test_the_details_of_a_version_can_change(vendor: Vendor) -> None:
    version = vendor.send(vendor.product(), "1.0", LODASH, customers=2)
    body = {"shipped_on": "2024-01-02", "supported_until": "2027-01-02"}

    vendor.call("PATCH", f"/versions/{version}", 204, json={**body, "customers": None})

    changed = vendor.version(version)
    assert {name: changed[name] for name in body} == body
    assert changed["customers"] is None
    vendor.call("DELETE", f"/versions/{version}", 204)
    vendor.call("GET", f"/versions/{version}", 404)


def test_the_names_of_the_products_are_unique(vendor: Vendor) -> None:
    first, _ = vendor.product("One"), vendor.product("Two")

    vendor.call("POST", "/products", 409, json={"name": "One"})
    vendor.call("PUT", f"/products/{first}", 409, json={"name": "Two"})
    changed = {"name": "One", "private_prefixes": ["@a/"]}
    assert vendor.call("PUT", f"/products/{first}", json=changed).json() == {
        "id": first,
        "demo": False,
        **changed,
    }
    vendor.call("POST", "/products", 422, json={"name": " \n "})


def test_a_check_is_asked_to_the_worker(vendor: Vendor, worker: Worker) -> None:
    product = vendor.product()
    version = vendor.send(product, "1.0", LODASH)
    worker.check()
    assert not vendor.version(version)["asked"]

    vendor.call("POST", f"/products/{product}/check", 202)

    asked = vendor.version(version)
    assert asked["asked"]
    # What is known stays while it is checked again.
    assert not asked["waiting"]


def test_an_outage_of_osv_is_shown(vendor: Vendor, worker: Worker) -> None:
    worker.check()
    assert vendor.call("GET", "/space").json()["osv"]["outage_at"] is None

    with worker.sessions.begin() as session:
        now = datetime.now(UTC)
        session.add(Run(finished_at=now, components=0, requests=3, error="status 503"))

    osv = vendor.call("GET", "/space").json()["osv"]
    assert osv["answered_at"]
    assert osv["outage_at"]


def test_a_request_has_a_size_and_a_rate(
    vendor: Vendor, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    large = {"name": "x" * MAX_REQUEST}
    assert client.post("/api/sillage/spaces", json=large).status_code == 413

    monkeypatch.setattr(routes, "BAD_SECRETS", Rate(2, 600))
    statuses = [client.get("/api/sillage/space").status_code for _ in range(4)]
    assert statuses == [401, 401, 429, 429]
    # The others are not blocked.
    vendor.call("GET", "/space")

    monkeypatch.setattr(routes, "NEW_SPACES", Rate(1, 3600))
    refused = client.post("/api/sillage/spaces", json={"name": "Second"})
    assert refused.status_code == 429
    assert int(refused.headers["retry-after"]) <= 3601


def test_the_page_of_another_origin_can_call(client: TestClient) -> None:
    headers = {
        "Origin": "http://page.test",
        "Access-Control-Request-Method": "PUT",
        "Access-Control-Request-Headers": "authorization,content-type",
    }

    answer = client.options("/api/sillage/space", headers=headers)

    assert answer.status_code == 200
    assert client.get("/api/version").headers["cache-control"] == "no-store"


def test_the_database_may_go_away(postgresql: Any) -> None:
    engine = create_engine({"DATABASE_URL": "postgresql://vps@127.0.0.1:1/vps"})
    headers = {"Authorization": "Bearer sillage_key_x"}

    answer = TestClient(create_app([], create_sessions(engine))).get(
        "/api/sillage/space", headers=headers
    )

    assert answer.status_code == 503
    assert answer.json()["detail"]["code"] == "unavailable"
