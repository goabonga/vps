# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the page shows of an account, and what it does without a key."""

import re
from typing import Any

from vps_api.chevetre.accounts import now


def test_the_page_makes_a_key_that_is_shown_once(gateway: Any, photo: bytes) -> None:
    account = gateway.account("one@customer.example")
    page = gateway.browser(account)
    made = page.post("/api/inference/keys", json={"name": "Shop", "monthly_limit": 10})
    assert made.status_code == 201, made.text
    secret = made.json()["secret"]
    program = gateway.client({"Authorization": f"Bearer {secret}"})
    assert program.post("/api/v1/images/balance", content=photo).status_code == 200
    seen = page.get("/api/inference/consumption")
    assert secret not in seen.text
    data = seen.json()
    assert (data["month"]["limit"], data["month"]["used"]) == (100, 0.2)
    assert data["keys"][0] | {"id": "", "created_at": ""} == {
        "id": "",
        "created_at": "",
        "name": "Shop",
        "hint": secret[-4:],
        "monthly_limit": 10,
        "used": 0.2,
        "revoked": False,
        "used_on": now().date().isoformat(),
    }
    assert data["days"][0]["requests"] == 1
    request = page.get("/api/inference/history").json()["requests"][0]
    assert (request["key"], request["model"], request["credits"]) == (
        "Shop",
        "balance",
        0.2,
    )


def test_the_page_shows_nothing_of_another(gateway: Any, photo: bytes) -> None:
    gateway.customer("one@customer.example").post(
        "/api/v1/images/balance", content=photo
    )
    page = gateway.browser(gateway.account("two@customer.example"))
    data = page.get("/api/inference/consumption").json()
    assert (data["month"]["used"], data["keys"], data["days"]) == (0, [], [])
    assert page.get("/api/inference/history").json()["requests"] == []


def test_the_page_tries_a_picture_without_a_key(gateway: Any, photo: bytes) -> None:
    page = gateway.browser(gateway.account("one@customer.example"))
    path = "/api/inference/try/images/straighten"
    assert page.post(path, content=photo).status_code == 200
    assert page.post("/api/inference/try/images/chat", content=photo).status_code == 404
    page.headers["Origin"] = "https://elsewhere.example"
    assert page.post(path, content=photo).status_code == 403
    assert gateway.client({}).get("/api/inference/consumption").status_code == 401


def test_the_offer_is_public(gateway: Any) -> None:
    answer = gateway.client({}).get("/api/inference/offer")
    # No number that a scanner takes for a date, such as a size in bytes.
    assert not re.search(r"\b(1\d|2[0-2])\d{8}\b", answer.text)
    offer = answer.json()
    assert [plan["name"] for plan in offer["plans"]] == ["small", "large"]
    machines = {one["id"]: one["inference"]["machine"] for one in offer["models"]}
    assert machines["qwen3-1.7b"] == "asleep"
    # What has no machine, and what waits for a word of the owner, are said so.
    assert machines["qwen3-14b"] == "on request"
    assert machines["gemma-3-4b"] == machines["background"] == "unavailable"
