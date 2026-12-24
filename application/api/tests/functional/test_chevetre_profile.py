# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of the account: what it exports and deletes."""

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd.models.chevetre import Account
from vps_bdd.models.inference import Key

YOU = "you@customer.example"
OTHER = "other@customer.example"


def new_key(client: TestClient) -> str:
    answer = client.post("/api/inference/keys", json={"name": "ci"})
    assert answer.status_code == 201, answer.text
    return str(answer.json()["secret"])


def forget(client: TestClient, email: str) -> Any:
    return client.request("DELETE", "/api/chevetre/account", json={"email": email})


def test_the_export_holds_everything_but_the_secrets(shop: Any) -> None:
    client, subscription = shop.subscriber(YOU)
    secret = new_key(client)
    shop.customer(OTHER)

    answer = client.get("/api/chevetre/account/export")

    said = answer.json()
    assert said["email"] == YOU
    assert said["stripe_customer"] == subscription["customer"]
    assert said["subscriptions"][0]["id"] == subscription["id"]
    assert len(said["orders"]) == len(said["keys"]) == len(said["sessions"]) == 1
    assert said["requests"] == said["jobs"] == []
    assert OTHER not in answer.text
    assert secret not in answer.text
    assert client.cookies["__Host-chevetre"] not in answer.text


def test_a_key_does_not_open_the_account(shop: Any) -> None:
    client = shop.customer(YOU)
    program = shop.visitor()
    program.headers["Authorization"] = f"Bearer {new_key(client)}"
    assert program.get("/api/chevetre/account/export").status_code == 401
    assert forget(program, YOU).status_code == 401


def test_a_deleted_account_leaves_nothing_and_pays_nothing(
    shop: Any, sessions: sessionmaker[Session]
) -> None:
    client, subscription = shop.subscriber(YOU)
    new_key(client)
    shop.customer(OTHER)
    assert forget(client, OTHER).status_code == 409

    assert forget(client, "You@Customer.example").status_code == 200

    assert subscription["status"] == "canceled"
    assert client.get("/api/chevetre/account").status_code == 401
    with sessions() as session:
        assert session.scalars(select(Account.email)).all() == [OTHER]
        assert session.scalar(select(func.count()).select_from(Key)) == 0
    # What Stripe still says of it is ignored.
    shop.till.deliver_all(client)


def test_nothing_is_deleted_while_stripe_still_charges(shop: Any) -> None:
    client, _ = shop.subscriber(YOU)
    shop.till.double.broken = True
    assert forget(client, YOU).status_code == 502
    shop.till.double.broken = False
    assert client.get("/api/chevetre/account").json()["email"] == YOU
