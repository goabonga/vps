# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the upgrade routes, without a database."""

import re
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vps_api import escales
from vps_api.main import create_app
from vps_bdd.engine import create_engine, create_sessions
from vps_escales.rules import catalogue

# Nothing listens there.
SESSIONS = create_sessions(
    create_engine({"DATABASE_URL": "postgresql://vps@127.0.0.1:1/vps"})
)
client = TestClient(create_app([], SESSIONS))

NEXTCLOUD = {"image": "docker.io/library/nextcloud", "tag": "34.0.1-apache"}


@pytest.fixture(autouse=True)
def nobody_called() -> Iterator[None]:
    escales.calls.periods.clear()
    escales.creations.periods.clear()
    yield


def test_the_catalogue_says_what_is_covered() -> None:
    response = client.get("/api/escales/catalogue")
    known = {app["id"]: app for app in response.json()}

    assert response.status_code == 200
    assert known.keys() == catalogue().keys()
    assert known["nextcloud"]["covered"] and known["nextcloud"]["rules"] > 5
    assert known["nextcloud"]["versions"][-1] == "35.0.4"
    assert not known["mariadb"]["covered"] and known["mariadb"]["versions"] == []
    # The page names what a step needs with it.
    assert known["immich-postgres"]["provides"] == "immich-postgresql"


def test_the_patterns_of_the_catalogue_work_in_a_browser() -> None:
    """JavaScript writes (?<name>, and has the rest of these patterns in common."""
    for app in catalogue().values():
        for image in app.images:
            if image.pattern:
                assert re.fullmatch(r"[\w()?<>.\\d*+-]+", image.pattern)


def test_a_plan_needs_no_database() -> None:
    response = client.post("/api/escales/plan", json={"services": [NEXTCLOUD]})
    plan = response.json()

    assert response.status_code == 200
    assert [step["new_tag"] for step in plan["steps"]] == [
        "34.0.7-apache",
        "35.0.4-apache",
    ]
    assert plan["services"][0]["status"] == "route"
    [backup] = {step["backup"]["source"] for step in plan["steps"]}
    assert backup.startswith("https://docs.nextcloud.com/")


@pytest.mark.parametrize(
    "service",
    [
        {**NEXTCLOUD, "environment": {"MYSQL_PASSWORD": "hunter2"}},
        {**NEXTCLOUD, "tag": "34.0.1 && reboot"},
        {**NEXTCLOUD, "tag": ""},
        {**NEXTCLOUD, "tag": "a" * 129},
        {**NEXTCLOUD, "version": "latest"},
        {**NEXTCLOUD, "target": "9" * 50},
        {"image": "registry.example/private/crm", "tag": "1.0"},
        {"image": "nextcloud", "tag": "34.0.1"},
    ],
)
def test_what_is_not_an_image_and_a_version_is_refused(service: Any) -> None:
    response = client.post("/api/escales/plan", json={"services": [service]})

    assert response.status_code == 422


@pytest.mark.parametrize("count", [0, 31])
def test_a_stack_has_a_few_services(count: int) -> None:
    body = {"services": [NEXTCLOUD] * count}

    assert client.post("/api/escales/plan", json=body).status_code == 422


def test_a_whole_compose_file_is_refused() -> None:
    body = {"services": [NEXTCLOUD], "compose": "services: {}"}

    assert client.post("/api/escales/plan", json=body).status_code == 422
    huge = client.post("/api/escales/plan", content=b" " * 70_000)
    assert huge.status_code == 413


def test_a_stack_cannot_be_saved_without_a_database() -> None:
    response = client.post("/api/escales/stacks", json={"services": [NEXTCLOUD]})

    assert response.status_code == 503
    assert response.json() == {"detail": "the database does not answer"}


def test_too_many_calls_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(escales.calls, "count", 2)
    answers = [client.get("/api/escales/catalogue").status_code for _ in range(3)]

    assert answers == [200, 200, 429]
    assert client.get("/api/health").status_code == 200


def test_the_page_may_send_the_secret_from_its_origin() -> None:
    page = TestClient(create_app(["http://page.test"], SESSIONS))
    asked = {
        "Origin": "http://page.test",
        "Access-Control-Request-Method": "PUT",
        "Access-Control-Request-Headers": "authorization,content-type",
    }
    response = page.options("/api/escales/stack", headers=asked)

    assert response.status_code == 200
