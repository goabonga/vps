# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of the sign-in: what opens an account, and what does not."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from vps_api.chevetre import accounts
from vps_api.chevetre.accounts import digest
from vps_bdd.models.chevetre import Account, Link, Order, SignedIn

LINKS = "/api/chevetre/links"
SESSION = "/api/chevetre/session"
YOU = "you@customer.example"
COOKIE = "__Host-chevetre"


def ask(client: TestClient, email: str = YOU) -> Any:
    return client.post(LINKS, json={"email": email})


def count(sessions: sessionmaker[Session], model: type[Any]) -> int:
    with sessions() as session:
        return session.scalar(select(func.count()).select_from(model)) or 0


def test_a_link_opens_an_account(
    client: TestClient, mailbox: Any, sessions: sessionmaker[Session]
) -> None:
    assert ask(client, " You@Customer.example").json() == {"minutes": 15}
    # Nothing is known of the address until its link is used.
    assert count(sessions, Account) == 0

    answer = client.post(SESSION, json={"secret": mailbox.link(YOU)})

    assert answer.json() == {"email": YOU}
    cookie = answer.headers["set-cookie"]
    for part in ("__Host-chevetre=", "HttpOnly", "Secure", "SameSite=strict", "Path=/"):
        assert part in cookie
    assert "Domain" not in cookie


def test_a_link_works_once(client: TestClient, api_of: Any, mailbox: Any) -> None:
    ask(client)
    secret = {"secret": mailbox.link(YOU)}

    assert client.post(SESSION, json=secret).status_code == 200
    again = api_of.client().post(SESSION, json=secret)
    assert again.status_code == 403
    assert "set-cookie" not in again.headers


def test_a_link_used_twice_at_the_same_time_works_once(
    api_of: Any, mailbox: Any
) -> None:
    ask(api_of.client())
    secret = {"secret": mailbox.link(YOU)}
    clients = [api_of.client() for _ in range(4)]

    def use(client: TestClient) -> int:
        code: int = client.post(SESSION, json=secret).status_code
        return code

    with ThreadPoolExecutor(4) as pool:
        assert sorted(pool.map(use, clients)) == [200, 403, 403, 403]


def test_a_link_does_not_last(
    client: TestClient, mailbox: Any, sessions: sessionmaker[Session]
) -> None:
    ask(client)
    with sessions.begin() as session:
        session.execute(update(Link).values(expires_at=datetime.now(UTC)))

    assert client.post(SESSION, json={"secret": mailbox.link(YOU)}).status_code == 403


def test_nothing_tells_whether_an_address_has_an_account(
    api_of: Any, mailbox: Any
) -> None:
    api_of.signed_in(YOU)
    client = api_of.client()

    known, unknown = ask(client), ask(client, "nobody@customer.example")

    assert (known.status_code, known.content) == (unknown.status_code, unknown.content)
    (first, second) = (
        mailbox.messages(to)[-1] for to in (YOU, "nobody@customer.example")
    )
    assert first["Subject"] == second["Subject"]


def test_an_address_is_not_flooded(client: TestClient, mailbox: Any) -> None:
    answers = {ask(client).content for _ in range(6)}

    # The page says the same: it would tell that somebody else asked.
    assert len(answers) == 1
    assert len(mailbox.messages()) == 3


def test_a_client_that_asks_too_much_waits(client: TestClient) -> None:
    codes = [ask(client, f"a{one}@customer.example").status_code for one in range(11)]

    assert codes == [202] * 10 + [429]


def test_the_links_of_everybody_are_limited(
    api_of: Any, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whatever the number of replicas and of clients."""
    monkeypatch.setattr(accounts, "LINKS_OF_AN_HOUR", 2)

    codes = [
        ask(api_of.client(), f"a{one}@customer.example").status_code for one in range(3)
    ]

    assert codes == [202, 202, 429]


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://evil.example"},
        # Another host of the same site, whose requests carry the cookie.
        {"Origin": "https://blog.shop.example"},
        {"Origin": "null"},
        {"Origin": ""},
        {"X-Chevetre": None},
    ],
)
def test_another_site_changes_nothing(
    api_of: Any, headers: dict[str, str | None]
) -> None:
    client = api_of.signed_in(YOU)
    for name, value in headers.items():
        del client.headers[name]
        if value is not None:
            client.headers[name] = value

    answer = client.delete(SESSION)

    assert answer.status_code == 403
    assert answer.json()["detail"]["code"] == "origin"
    assert ask(client).status_code == 403


def test_only_the_page_reads_the_answers(client: TestClient) -> None:
    def allowed(origin: str) -> tuple[str | None, str | None]:
        asked = {"Origin": origin, "Access-Control-Request-Method": "DELETE"}
        headers = client.options(SESSION, headers=asked).headers
        origin_header = headers.get("access-control-allow-origin")
        return origin_header, headers.get("access-control-allow-credentials")

    assert allowed("https://shop.example") == ("https://shop.example", "true")
    assert allowed("https://evil.example")[0] is None


def test_signing_out_ends_the_session(api_of: Any) -> None:
    here, elsewhere = api_of.signed_in(YOU), api_of.signed_in(YOU)
    stolen = here.cookies[COOKIE]

    assert here.delete(SESSION).status_code == 200
    assert COOKIE not in here.cookies
    thief = api_of.client()
    thief.cookies[COOKIE] = stolen
    assert thief.delete(SESSION).status_code == 401

    assert elsewhere.delete(SESSION, params={"everywhere": True}).status_code == 200


def test_signing_out_everywhere_ends_every_session(
    api_of: Any, sessions: sessionmaker[Session]
) -> None:
    here, elsewhere = api_of.signed_in(YOU), api_of.signed_in(YOU)
    other = api_of.signed_in("other@customer.example")

    here.delete(SESSION, params={"everywhere": True})

    assert elsewhere.delete(SESSION).status_code == 401
    assert other.delete(SESSION).status_code == 200


def test_the_database_holds_no_secret(
    api_of: Any, mailbox: Any, sessions: sessionmaker[Session]
) -> None:
    client = api_of.signed_in(YOU)
    secrets = [mailbox.link(YOU), client.cookies[COOKIE]]

    with sessions() as session:
        for table in ("chevetre_link", "chevetre_session"):
            rows = session.scalars(text(f"SELECT t::text FROM {table} t")).all()  # noqa: S608
            assert rows
            assert not [row for row in rows if any(one in row for one in secrets)]


def test_what_is_old_is_forgotten(api_of: Any, sessions: sessionmaker[Session]) -> None:
    long_ago = datetime.now(UTC) - timedelta(days=800)
    with sessions.begin() as session:
        unused = Account(email="old@customer.example", seen_at=long_ago)
        payer = Account(email="payer@customer.example", seen_at=long_ago)
        session.add_all([unused, payer])
        session.flush()
        order = {"period": "month", "amount": 1900, "currency": "eur"}
        session.add_all(
            [
                Order(
                    account_id=payer.id, terms_version="1", as_business=True, **order
                ),
                SignedIn(
                    token_hash=digest("0"), account_id=payer.id, expires_at=long_ago
                ),
                Link(
                    token_hash=digest("0"),
                    email="old@customer.example",
                    created_at=long_ago,
                    expires_at=long_ago,
                ),
            ]
        )

    api_of.signed_in(YOU)

    with sessions() as session:
        emails = set(session.scalars(select(Account.email)))
    assert emails == {"payer@customer.example", YOU}
    assert count(sessions, Link) == 1
    assert count(sessions, SignedIn) == 1


def test_the_accounts_stay_closed_without_emails(api_of: Any) -> None:
    answer = ask(api_of.client(mail_directory=None))

    assert answer.status_code == 409
    assert answer.json()["detail"]["code"] == "closed"


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"[]",
        b'{"email": 3}',
        b'{"email": "\\ud800@customer.example"}',
        b'{"email": "a\\u0000@customer.example"}',
        b"\xff\xfe",
        b'{"email": "' + b"a" * 5000 + b'"}',
    ],
)
def test_a_wrong_request_is_refused_without_repeating_it(
    client: TestClient, body: bytes
) -> None:
    answer = client.post(
        LINKS, content=body, headers={"Content-Type": "application/json"}
    )

    assert answer.status_code == 422
    assert "customer.example" not in answer.text
    assert "aaaa" not in answer.text


def test_a_request_that_is_too_large_is_refused(client: TestClient) -> None:
    body = {"email": "a" * 100_000}

    assert client.post(LINKS, json=body).status_code == 413
