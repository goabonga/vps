# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of the account: what it shows, exports and deletes."""

from typing import Any

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd.models.chevetre import Account, Download, Token

YOU = "you@customer.example"
OTHER = "other@customer.example"


def ask(
    client: TestClient, number: str = "1.0.0", slug: str = "paid-server"
) -> httpx.Response:
    answer: httpx.Response = client.post(
        "/api/chevetre/downloads", json={"slug": slug, "number": number}
    )
    return answer


def new_token(client: TestClient, name: str = "ci") -> str:
    answer = client.post("/api/chevetre/tokens", json={"name": name})
    assert answer.status_code == 201, answer.text
    token: str = answer.json()["token"]
    return token


def test_a_customer_never_sees_another_one(
    shop: Any, reader: tuple[TestClient, Any]
) -> None:
    client, _ = reader
    client.get(ask(client).json()["path"])
    new_token(client)
    other = shop.customer(OTHER)

    account = other.get("/api/chevetre/account").json()
    export = other.get("/api/chevetre/account/export")

    assert account["email"] == OTHER
    assert account["subscription"]["state"] == "none"
    assert account["downloads"] == account["tokens"] == []
    assert YOU not in export.text
    assert export.json()["orders"] == export.json()["subscriptions"] == []


def test_the_export_holds_everything_but_the_secrets(
    reader: tuple[TestClient, Any],
) -> None:
    client, subscription = reader
    client.get(ask(client).json()["path"])
    token = new_token(client)

    answer = client.get("/api/chevetre/account/export")

    said = answer.json()
    assert said["email"] == YOU
    assert said["stripe_customer"] == subscription["customer"]
    assert said["orders"][0]["delivery_asked_at"]
    assert said["subscriptions"][0]["id"] == subscription["id"]
    assert len(said["downloads"]) == len(said["tokens"]) == len(said["sessions"]) == 1
    assert token not in answer.text
    assert client.cookies["__Host-chevetre"] not in answer.text


def test_a_token_does_not_open_the_account(
    shop: Any, reader: tuple[TestClient, Any]
) -> None:
    script = shop.visitor()
    script.headers["Authorization"] = f"Bearer {new_token(reader[0])}"

    assert script.get("/api/chevetre/account/export").status_code == 401
    assert forget(script, YOU).status_code == 401


def forget(client: TestClient, email: str) -> httpx.Response:
    answer: httpx.Response = client.request(
        "DELETE", "/api/chevetre/account", json={"email": email}
    )
    return answer


def test_a_deleted_account_leaves_nothing_and_pays_nothing(
    shop: Any, reader: tuple[TestClient, Any], sessions: sessionmaker[Session]
) -> None:
    client, subscription = reader
    client.get(ask(client).json()["path"])
    new_token(client)
    shop.customer(OTHER)
    assert forget(client, OTHER).status_code == 409

    assert forget(client, "You@Customer.example").status_code == 200

    assert subscription["status"] == "canceled"
    assert client.get("/api/chevetre/account").status_code == 401
    with sessions() as session:
        assert session.scalars(select(Account.email)).all() == [OTHER]
        for model in (Download, Token):
            assert session.scalar(select(func.count()).select_from(model)) == 0
    # What Stripe still says of it is ignored.
    shop.till.deliver_all(client)


def test_nothing_is_deleted_while_stripe_still_charges(
    shop: Any, reader: tuple[TestClient, Any]
) -> None:
    client, _ = reader
    shop.till.double.broken = True

    assert forget(client, YOU).status_code == 502

    shop.till.double.broken = False
    assert client.get("/api/chevetre/account").json()["email"] == YOU


def test_a_page_of_payment_dies_with_the_account(shop: Any) -> None:
    client = shop.customer(YOU)
    session = shop.order(client).json()["url"].rpartition("/")[2]

    assert forget(client, YOU).status_code == 200

    assert shop.till.double.sessions[session]["status"] == "expired"
