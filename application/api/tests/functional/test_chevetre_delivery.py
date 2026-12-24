# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of the deliveries: who has the files, and who does not."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd.models.chevetre import Download

YOU = "you@customer.example"
OTHER = "other@customer.example"
DOC = "/api/chevetre/docs/paid-server/1.0.0/first-steps"


def ask(
    client: TestClient, number: str = "1.0.0", slug: str = "paid-server"
) -> httpx.Response:
    answer: httpx.Response = client.post(
        "/api/chevetre/downloads", json={"slug": slug, "number": number}
    )
    return answer


def code_of(answer: httpx.Response) -> tuple[int, str]:
    return answer.status_code, answer.json()["detail"]["code"]


def downloads(client: TestClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = client.get("/api/chevetre/account").json()[
        "downloads"
    ]
    return found


def test_a_subscriber_downloads_and_it_is_recorded(
    reader: tuple[TestClient, Any], package: Path
) -> None:
    client, _ = reader
    address = ask(client).json()
    assert address["seconds"] == 60
    assert downloads(client) == []

    answer = client.get(address["path"])

    assert answer.content == package.read_bytes()
    assert answer.headers["content-type"] == "application/zip"
    assert 'filename="paid-server-1.0.0.zip"' in answer.headers["content-disposition"]
    assert answer.headers["cache-control"] == "no-store"
    (kept,) = downloads(client)
    assert (kept["slug"], kept["number"], kept["via"]) == (
        "paid-server",
        "1.0.0",
        "page",
    )


def test_an_address_works_once(reader: tuple[TestClient, Any]) -> None:
    client, _ = reader
    path = ask(client).json()["path"]

    with ThreadPoolExecutor(3) as pool:
        codes = sorted(pool.map(lambda _: client.get(path).status_code, range(3)))

    assert codes == [200, 403, 403]
    assert len(downloads(client)) == 1


def test_an_address_does_not_last(
    reader: tuple[TestClient, Any], sessions: sessionmaker[Session]
) -> None:
    client, _ = reader
    path = ask(client).json()["path"]
    with sessions.begin() as session:
        session.execute(update(Download).values(expires_at=datetime.now(UTC)))

    assert code_of(client.get(path)) == (403, "address")


def test_the_right_is_checked_when_the_file_leaves(
    shop: Any, reader: tuple[TestClient, Any]
) -> None:
    """Not only when the address is given."""
    client, subscription = reader
    path = ask(client).json()["path"]
    shop.till.double.refund(subscription)
    shop.till.deliver_all(client)

    assert code_of(client.get(path)) == (403, "no-access")
    assert downloads(client) == []


def test_without_an_account_or_a_subscription_nothing_is_delivered(
    shop: Any, package: Path
) -> None:
    visitor, client = shop.visitor(), shop.customer(YOU)

    assert code_of(ask(visitor)) == (401, "signed-out")
    assert code_of(visitor.get(DOC)) == (401, "signed-out")
    assert code_of(ask(client)) == (403, "no-access")
    assert code_of(client.get(DOC)) == (403, "no-access")


@pytest.mark.parametrize("end", ["ended", "unpaid", "refunded", "disputed"])
def test_a_former_or_unpaid_subscriber_is_refused(
    shop: Any, reader: tuple[TestClient, Any], end: str
) -> None:
    client, subscription = reader
    assert ask(client).status_code == 200
    double = shop.till.double
    match end:
        case "ended":
            double.end(subscription)
        case "unpaid":
            double.renew(subscription, paid=False)
            double.give_up(subscription)
        case "refunded":
            double.refund(subscription)
        case "disputed":
            double.dispute(subscription)
    shop.till.deliver_all(client)

    assert code_of(ask(client)) == (403, "no-access")
    assert code_of(client.get(DOC)) == (403, "no-access")
    # The account and its history stay, and so do the samples.
    assert client.get("/api/chevetre/account").status_code == 200
    assert ask(client, slug="sample").status_code == 200


def test_a_paid_file_needs_the_request_of_the_customer(
    shop: Any, package: Path
) -> None:
    """Until then, the customer can withdraw and be paid back."""
    client, _ = shop.subscriber(YOU)

    assert code_of(ask(client)) == (409, "delivery")
    assert code_of(client.get(DOC)) == (409, "delivery")
    assert ask(client, slug="sample").status_code == 200

    client.post("/api/chevetre/delivery")
    assert ask(client).status_code == 200


def test_the_documentation_is_read_online(
    shop: Any, reader: tuple[TestClient, Any]
) -> None:
    client, _ = reader

    assert client.get(DOC).json() == {
        "title": "First steps",
        "text": "# First steps\n\nVersion 1.0.0.",
    }
    assert client.get(DOC.replace("first-steps", "other")).status_code == 404
    sample = DOC.replace("paid-server", "sample")
    assert shop.visitor().get(sample).status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        {"slug": "../../etc/passwd", "number": "1.0.0"},
        {"slug": "paid-server", "number": "../1.0.0"},
        {"slug": "paid-server", "number": "1.0.0/../../x"},
        {"slug": "paid-server\0", "number": "1.0.0"},
        {"slug": "paid-server", "number": "1.0.0\n"},
        {"slug": ["paid-server"], "number": "1.0.0"},
        {"slug": "other", "number": "1.0.0"},
        {"slug": "paid-server", "number": "9.9.9"},
    ],
)
def test_no_path_comes_from_the_customer(
    reader: tuple[TestClient, Any], body: dict[str, Any]
) -> None:
    client, _ = reader

    answer = client.post("/api/chevetre/downloads", json=body)

    assert answer.status_code in (404, 422)


@pytest.mark.parametrize(
    "path",
    [
        "downloads/..%2f..%2f..%2fetc%2fpasswd",
        "downloads/" + "a" * 43,
        "docs/..%2f..%2fetc/1.0.0/passwd",
        "docs/paid-server/1.0.0/..%2fCHANGELOG",
    ],
)
def test_no_address_leaves_the_catalogue(
    reader: tuple[TestClient, Any], path: str
) -> None:
    client, _ = reader

    assert client.get(f"/api/chevetre/{path}").status_code in (401, 403, 404, 422)


def test_a_missing_file_is_not_recorded(
    reader: tuple[TestClient, Any], settings: Any
) -> None:
    client, _ = reader
    path = ask(client).json()["path"]
    for file in settings.catalogue.iterdir():
        file.unlink()

    assert code_of(client.get(path)) == (503, "no-file")
    assert downloads(client) == []


def test_addresses_that_were_not_used_are_forgotten(
    reader: tuple[TestClient, Any], sessions: sessionmaker[Session]
) -> None:
    client, _ = reader
    ask(client)
    with sessions.begin() as session:
        ago = datetime.now(UTC) - timedelta(days=2)
        session.execute(update(Download).values(created_at=ago))
    ask(client)

    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Download)) == 1
