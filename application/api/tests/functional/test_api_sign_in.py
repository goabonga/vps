# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: the api and the real accounts, on a real PostgreSQL."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from auth_neighbours import migrated_database, open_world
from auth_world import API, ME, SECRETS, World, clients
from fastapi.testclient import TestClient

from vps_api.accounts import Accounts
from vps_api.main import create_app
from vps_bdd.engine import create_engine, create_sessions


@pytest.fixture(scope="module")
def auth_migrated(postgresql: Any) -> str:
    return migrated_database(postgresql)


@pytest.fixture
def world(postgresql: Any, auth_migrated: str) -> Iterator[World]:
    known = clients()
    # The role that a route of the api needs.
    object.__setattr__(known[API], "roles", frozenset({"admin", "reader"}))
    with open_world(postgresql.create(template=auth_migrated), known) as world:
        yield world


@pytest.fixture
def api(world: World, tmp_path: Path) -> Iterator[TestClient]:
    secret = tmp_path / "secret"
    secret.write_text(SECRETS[API])
    transport = httpx.ASGITransport(world.internal)
    accounts = Accounts("https://internal.test", API, secret, None, transport)
    sessions = create_sessions(
        create_engine({"DATABASE_URL": "postgresql://vps@127.0.0.1:1/vps"})
    )
    with TestClient(create_app([], sessions, accounts)) as client:
        yield client


def call(api: TestClient, token: str, path: str = "/api/me") -> httpx.Response:
    answer: httpx.Response = api.get(path, headers={"Authorization": f"Bearer {token}"})
    return answer


def test_somebody_who_signed_in_is_known(world: World, api: TestClient) -> None:
    token = world.tokens(world.signed_in())["access_token"]

    answer = call(api, token)

    assert answer.status_code == 200, answer.text
    assert answer.json() == {"id": str(world.account().id), "roles": []}


def test_a_role_counts_at_the_next_request(world: World, api: TestClient) -> None:
    token = world.tokens(world.signed_in())["access_token"]
    assert call(api, token, "/api/admin").status_code == 403

    world.admin("group", "create", "admins")
    world.admin("group", "give", "admins", API, "admin")
    world.admin("group", "add", "admins", ME)
    assert call(api, token, "/api/admin").status_code == 200
    assert call(api, token).json()["roles"] == ["admin"]

    world.admin("group", "remove", "admins", ME)
    assert call(api, token, "/api/admin").status_code == 403
    assert call(api, token).json()["roles"] == []


def test_a_token_ends_with_its_time(world: World, api: TestClient) -> None:
    token = world.tokens(world.signed_in())["access_token"]
    assert call(api, token).status_code == 200

    world.clock.advance(minutes=5)

    assert call(api, token).status_code == 401


@pytest.mark.parametrize("command", ["sign-out", "disable"])
def test_a_token_ends_with_the_session(
    world: World, api: TestClient, command: str
) -> None:
    token = world.tokens(world.signed_in())["access_token"]
    assert call(api, token).status_code == 200

    world.admin(command, ME)

    assert call(api, token).status_code == 401


def test_a_token_that_was_given_back_is_refused(world: World, api: TestClient) -> None:
    given = world.tokens(world.signed_in())
    assert world.call("/revoke", token=given["refresh_token"]).status_code == 200

    assert call(api, given["access_token"]).status_code == 401


def test_only_an_access_token_opens_the_api(world: World, api: TestClient) -> None:
    given = world.tokens(world.signed_in())

    for name in ("id_token", "refresh_token"):
        assert call(api, given[name]).status_code == 401
    head, payload, signature = given["access_token"].split(".")
    changed = signature[:-8] + ("A" * 8 if signature[-8:] != "A" * 8 else "B" * 8)
    assert call(api, f"{head}.{payload}.{changed}").status_code == 401


def test_a_token_for_another_service_is_refused(world: World, api: TestClient) -> None:
    """Without this api among its audiences, the accounts say that it is not active."""
    object.__setattr__(world.service.settings.clients["ours"], "audiences", ())
    token = world.tokens(world.signed_in())["access_token"]

    assert call(api, token).status_code == 401


def test_a_wrong_secret_refuses_everybody(
    world: World, api: TestClient, tmp_path: Path
) -> None:
    token = world.tokens(world.signed_in())["access_token"]
    (tmp_path / "secret").write_text("w" * 40)

    assert call(api, token).status_code == 503


def test_without_the_database_of_the_accounts_nobody_enters(
    world: World, api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = world.tokens(world.signed_in())["access_token"]
    nothing = create_engine({"DATABASE_URL": "postgresql://auth@127.0.0.1:1/auth"})
    monkeypatch.setattr(world.service.sessions, "kw", {"bind": nothing})

    assert call(api, token).status_code == 503
    assert api.get("/api/health").status_code == 200
