# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of the updates that a script follows with a token."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd.models.chevetre import Token

YOU = "you@customer.example"
OTHER = "other@customer.example"


def code_of(answer: httpx.Response) -> tuple[int, str]:
    return answer.status_code, answer.json()["detail"]["code"]


def downloads(client: TestClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = client.get("/api/chevetre/account").json()[
        "downloads"
    ]
    return found


def new_token(client: TestClient, name: str = "ci") -> str:
    answer = client.post("/api/chevetre/tokens", json={"name": name})
    assert answer.status_code == 201, answer.text
    token: str = answer.json()["token"]
    return token


@pytest.mark.parametrize("path", ["paid-server", "paid-server/file"])
def test_a_script_has_the_rights_of_its_customer(
    shop: Any, package: Path, path: str
) -> None:
    client, subscription = shop.subscriber(YOU)
    token = {"Authorization": f"Bearer {new_token(client)}"}
    route = f"/api/chevetre/updates/{path}"
    assert code_of(client.get(route, headers=token)) == (409, "delivery")

    client.post("/api/chevetre/delivery")
    assert client.get(route, headers=token).status_code == 200

    shop.till.double.end(subscription)
    shop.till.deliver_all(client)
    assert code_of(client.get(route, headers=token)) == (403, "no-access")


def test_a_script_follows_the_updates(
    shop: Any, publisher: Any, reader: tuple[TestClient, Any], package: Path
) -> None:
    client, _ = reader
    script = shop.visitor()
    script.headers["Authorization"] = f"Bearer {new_token(client)}"
    route = "/api/chevetre/updates/paid-server"

    first = script.get(route).json()
    assert (first["number"], first["newer"]) == ("1.0.0", True)
    assert script.get(first["path"]).content == package.read_bytes()
    assert not script.get(route, params={"have": "1.0.0"}).json()["newer"]
    nothing = script.get(f"{route}/file", params={"have": "1.0.0"})
    assert (nothing.status_code, nothing.content) == (204, b"")

    package = publisher.package("1.10.0")
    publisher.send(client, package)
    update = script.get(route, params={"have": "1.9.0"}).json()
    assert (update["number"], update["newer"]) == ("1.10.0", True)
    assert update["changelog"] == "- What 1.10.0 changes."
    newer = script.get(f"{route}/file", params={"have": "1.9.0"})
    assert newer.content == package.read_bytes()

    assert [one["via"] for one in downloads(client)] == ["token", "token"]
    (token,) = client.get("/api/chevetre/account").json()["tokens"]
    assert token["used_on"]
    assert "token" not in token


def test_a_token_only_opens_the_updates(
    shop: Any, reader: tuple[TestClient, Any]
) -> None:
    script = shop.visitor()
    script.headers["Authorization"] = f"Bearer {new_token(reader[0])}"

    assert script.get("/api/chevetre/account").status_code == 401
    assert script.post("/api/chevetre/tokens", json={"name": "a"}).status_code == 401


@pytest.mark.parametrize(
    "header", ["", "Bearer", "Bearer ", "Bearer chv_nothing", "Basic chv_nothing"]
)
def test_a_wrong_token_is_refused(shop: Any, package: Path, header: str) -> None:
    answer = shop.visitor().get(
        "/api/chevetre/updates/paid-server", headers={"Authorization": header}
    )

    assert code_of(answer) == (401, "token")


def test_a_revoked_or_old_token_stops_at_once(
    shop: Any, reader: tuple[TestClient, Any], sessions: sessionmaker[Session]
) -> None:
    client, _ = reader
    route = "/api/chevetre/updates/paid-server"
    revoked, old = (
        {"Authorization": f"Bearer {new_token(client, name)}"}
        for name in ("revoked", "old")
    )
    assert client.get(route, headers=revoked).status_code == 200
    first = client.get("/api/chevetre/account").json()["tokens"][0]["id"]

    # Another customer cannot do it, nor learn that it exists.
    stranger = shop.customer(OTHER)
    assert stranger.delete(f"/api/chevetre/tokens/{first}").status_code == 404
    assert client.get(route, headers=revoked).status_code == 200

    assert client.delete(f"/api/chevetre/tokens/{first}").status_code == 200
    assert client.get(route, headers=revoked).status_code == 401
    with sessions.begin() as session:
        session.execute(update(Token).values(expires_at=datetime.now(UTC)))
    assert client.get(route, headers=old).status_code == 401


def test_the_tokens_are_not_countless(shop: Any) -> None:
    client = shop.customer(YOU)
    for number in range(10):
        new_token(client, f"token {number}")

    answer = client.post("/api/chevetre/tokens", json={"name": "one more"})

    assert code_of(answer) == (409, "tokens")
