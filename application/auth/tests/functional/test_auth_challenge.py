# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""The page of an application of ours asks for the password itself."""

import base64
import hashlib
import re
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import jwt
import pytest
from auth_world import ME, OURS, PASSWORD, SECRETS, VERIFIER, World, clients
from sqlalchemy import func, select

from vps_auth import accounts
from vps_auth.models import Attempt, Event, SignIn
from vps_auth.service import SIGN_IN_ACCOUNT

HERE, ELSEWHERE = "203.0.113.20", "203.0.113.21"
BOSS = "boss@mail.test"
NEW, SENTENCE = "new@mail.test", "a sentence that is long"
PAGE = f"{OURS}/"
FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Firefox/140.0"
CHALLENGE = (
    base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest())
    .rstrip(b"=")
    .decode()
)


@pytest.fixture
def world(make_world: Callable[..., World]) -> World:
    """Only "ours" asks for the password on its page."""
    known = clients()
    known["ours"] = replace(
        known["ours"], authorization_challenge=True, sign_up_uri=PAGE
    )
    made = make_world(clients=known)
    made.open_account()
    return made


def ask(world: World, client: str = "ours", **changed: str) -> Any:
    values = {
        "response_type": "code",
        "scope": "openid",
        "code_challenge": CHALLENGE,
        "code_challenge_method": "S256",
        "nonce": "a-nonce",
        "client_address": HERE,
        "user_agent": FIREFOX,
        **changed,
    }
    sent = {name: value for name, value in values.items() if value}
    return world.call("/authorize-challenge", client, **sent)


def password(world: World, email: str = ME, typed: str = PASSWORD, **more: str) -> Any:
    return ask(world, username=email, password=typed, **more)


def exchange(world: World, code: str, client: str = "ours", **more: str) -> Any:
    values = {"grant_type": "authorization_code", "code": code}
    return world.call("/token", client, **values, code_verifier=VERIFIER, **more)


def error(answer: Any) -> tuple[int, str]:
    return answer.status_code, answer.json()["error"]


def events(world: World, kind: str) -> list[Event]:
    with world.service.sessions() as db:
        query = select(Event).where(Event.kind == kind).order_by(Event.id)
        return list(db.scalars(query))


def count_sessions(world: World) -> int:
    with world.service.sessions() as db:
        return db.scalar(select(func.count()).select_from(SignIn)) or 0


# --- who may ask ---


def test_a_password_gives_a_code_then_tokens(world: World) -> None:
    answer = password(world)
    assert answer.status_code == 200, answer.text
    assert answer.headers["cache-control"] == "no-store"
    assert "set-cookie" not in answer.headers
    tokens = exchange(world, answer.json()["authorization_code"]).json()
    claims = jwt.decode(tokens["id_token"], options={"verify_signature": False})
    assert (claims["sub"], claims["nonce"]) == (str(world.account().id), "a-nonce")
    assert claims["amr"] == ["pwd"]
    assert world.is_active(tokens["access_token"])
    assert world.refresh(tokens["refresh_token"]).status_code == 200


def test_only_an_application_that_is_declared_for_it(world: World) -> None:
    assert error(password(world, client="app")) == (400, "unauthorized_client")
    # Nothing was tried.
    assert events(world, "sign-in") == events(world, "sign-in-refused") == []


def test_only_with_its_secret(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(SECRETS, "ours", "x" * 40)
    assert error(password(world)) == (401, "invalid_client")
    assert events(world, "sign-in") == []


def test_the_browser_of_somebody_cannot_ask(world: World) -> None:
    browser = world.browser()
    values = {"client_id": "ours", "username": ME, "password": PASSWORD}
    answer = browser.post("/authorize-challenge", data=values)
    assert error(answer) == (401, "invalid_client")


def test_discovery_only_names_it_when_somebody_uses_it(
    world: World, make_world: Callable[..., World]
) -> None:
    path, name = "/.well-known/openid-configuration", "authorization_challenge_endpoint"
    assert world.browser().get(path).json()[name].endswith("/authorize-challenge")
    assert name not in make_world().browser().get(path).json()


@pytest.mark.parametrize(
    "changed",
    [
        {"client_address": ""},
        {"client_address": "somewhere"},
        {"client_address": "192.0.2.1, 192.0.2.2"},
        {"response_type": ""},
        {"response_type": "token"},
        {"code_challenge": ""},
        {"code_challenge_method": "plain"},
        {"password": ""},
        {"username": ""},
    ],
)
def test_a_request_that_is_not_whole_is_refused(
    world: World, changed: dict[str, str]
) -> None:
    values = {"username": ME, "password": PASSWORD, **changed}
    answer = ask(world, **values)
    assert answer.status_code == 400
    assert "authorization_code" not in answer.json()
    assert events(world, "sign-in") == []


def test_the_code_is_for_this_request_only(world: World) -> None:
    def code() -> str:
        return str(password(world).json()["authorization_code"])

    assert error(exchange(world, code(), "app")) == (400, "invalid_grant")
    other = {"redirect_uri": "https://ours.test/back"}
    assert error(exchange(world, code(), **other)) == (400, "invalid_grant")
    values = {"grant_type": "authorization_code", "code": code()}
    wrong = world.call("/token", "ours", **values, code_verifier="b" * 43)
    assert wrong.status_code == 400
    used = code()
    assert exchange(world, used).status_code == 200
    assert error(exchange(world, used)) == (400, "invalid_grant")


# --- the same protections as our pages ---


def test_nothing_says_whether_an_account_exists(world: World) -> None:
    world.open_account("closed@mail.test")
    world.admin("disable", "closed@mail.test")
    answers = [
        password(world, typed="wrong"),
        password(world, "nobody@mail.test"),
        password(world, "closed@mail.test"),
        password(world, "not an address"),
    ]
    assert {(a.status_code, a.text) for a in answers} == {
        (400, '{"error":"invalid_credentials"}')
    }


def test_the_limits_count_the_person_and_not_the_server(world: World) -> None:
    for _ in range(10):
        assert password(world, typed="wrong").status_code == 400
    refused = password(world)
    assert error(refused) == (429, "temporarily_unavailable")
    assert "retry-after" in refused.headers
    # Somebody else comes through the same server.
    assert password(world, client_address=ELSEWHERE).status_code == 200


def test_the_limits_are_the_ones_of_our_pages(world: World) -> None:
    """Changing from one to the other gives no more tries."""
    browser = world.browser(HERE)
    for _ in range(5):
        browser.submit("/sign-in", email=ME, password="wrong")
        password(world, typed="wrong")
    assert password(world).status_code == 429
    page = browser.submit("/sign-in", email=ME, password=PASSWORD)
    assert page.status_code == 429


def test_a_network_of_ipv6_is_one_person(world: World) -> None:
    for number in range(10):
        password(world, typed="wrong", client_address=f"2001:db8:1:2::{number:x}")
    assert password(world, client_address="2001:db8:1:2:ffff::1").status_code == 429
    (*_, last) = events(world, "sign-in-refused")
    assert last.address == "2001:db8:1:2::/64"


def test_an_attack_is_seen_from_there_too(world: World) -> None:
    for number in range(20):
        password(world, typed="wrong", client_address=f"198.51.100.{number}")
    answers = [
        password(world, typed="wrong", client_address=ELSEWHERE).status_code
        for _ in range(4)
    ]
    # As on our pages: three tries for one address, in the place of ten.
    assert answers == [400, 400, 400, 429]


def test_what_is_written_names_the_person_and_the_application(world: World) -> None:
    password(world, typed="wrong")
    password(world)
    (refused,) = events(world, "sign-in-refused")
    (done,) = events(world, "sign-in")
    assert refused.address == done.address == HERE
    assert done.client_id == "ours"
    with world.service.sessions() as db:
        session = db.scalars(select(SignIn)).one()
        assert (session.address, session.browser) == (HERE, "Firefox on Linux")


def test_a_new_browser_is_told_once(world: World) -> None:
    known = password(world).json()["known_browser"]
    world.deliver()
    ((to, _, text),) = world.mailbox.messages
    assert to == ME
    assert "Firefox on Linux" in text
    assert HERE in text
    assert password(world, known_browser=known).status_code == 200
    world.deliver()
    assert len(world.mailbox.messages) == 1
    assert password(world, known_browser=known[1:]).status_code == 200
    world.deliver()
    assert len(world.mailbox.messages) == 2


def test_a_known_browser_keeps_its_own_limit(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    known = password(world).json()["known_browser"]
    few = replace(SIGN_IN_ACCOUNT, most=5)
    monkeypatch.setattr(accounts, "SIGN_IN_ACCOUNT", few)
    for number in range(6):
        password(world, typed="wrong", client_address=f"198.51.{number}.1")
    assert password(world, client_address=ELSEWHERE).status_code == 429
    assert password(world, known_browser=known).status_code == 200


def test_a_session_from_there_opens_nothing_here(world: World) -> None:
    """The identifier of the session is in the tokens: it must not be a cookie."""
    tokens = exchange(world, password(world).json()["authorization_code"]).json()
    claims = jwt.decode(tokens["id_token"], options={"verify_signature": False})
    for value in (claims["sid"], f"elsewhere {claims['sid']}"):
        browser = world.browser()
        browser.cookies.set("__Host-session", value.replace(" ", "%20"))
        assert browser.get("/account").headers["location"] == "/sign-in"


def test_giving_the_tokens_back_ends_the_session(world: World) -> None:
    tokens = exchange(world, password(world).json()["authorization_code"]).json()
    assert count_sessions(world) == 1
    world.call("/revoke", "ours", token=tokens["refresh_token"])
    assert count_sessions(world) == 0
    assert not world.is_active(tokens["access_token"])


def test_the_owner_ends_it_from_their_account(world: World) -> None:
    tokens = exchange(world, password(world).json()["authorization_code"]).json()
    world.admin("sign-out", ME)
    assert not world.is_active(tokens["access_token"])


# --- the second factor ---


@pytest.fixture
def secret(world: World) -> bytes:
    """Of the authenticator that was just added. Its first code can be used."""
    found: bytes = world.add_totp(world.signed_in())
    world.clock.advance(minutes=1)
    return found


def test_the_password_is_not_enough_with_a_factor(world: World, secret: bytes) -> None:
    before = count_sessions(world)
    asked = password(world)
    assert error(asked) == (403, "insufficient_authorization")
    assert asked.json()["factors"] == ["authenticator", "recovery-code"]
    assert count_sessions(world) == before
    session = asked.json()["auth_session"]

    wrong = ask(world, auth_session=session, otp="000000")
    assert error(wrong) == (400, "invalid_credentials")
    done = ask(world, auth_session=session, otp=world.code(secret))
    assert done.status_code == 200, done.text
    tokens = exchange(world, done.json()["authorization_code"]).json()
    claims = jwt.decode(tokens["id_token"], options={"verify_signature": False})
    assert claims["acr"] == "mfa"
    # It is over.
    again = ask(world, auth_session=session, otp=world.codes[0])
    assert error(again) == (400, "invalid_session")


def test_a_recovery_code_works_once_and_is_told(world: World, secret: bytes) -> None:
    session = password(world).json()["auth_session"]
    assert ask(world, auth_session=session, otp=world.codes[0]).status_code == 200
    world.deliver()
    assert any("9 are left" in text for _, _, text in world.mailbox.messages)
    session = password(world).json()["auth_session"]
    assert ask(world, auth_session=session, otp=world.codes[0]).status_code == 400


def test_an_unfinished_sign_in_is_for_one_request(world: World, secret: bytes) -> None:
    session = password(world).json()["auth_session"]
    code = world.code(secret)
    other = "c" * 43
    changed = ask(world, auth_session=session, otp=code, code_challenge=other)
    assert error(changed) == (400, "invalid_session")
    world.clock.advance(minutes=11)
    late = ask(world, auth_session=session, otp=world.code(secret))
    assert error(late) == (400, "invalid_session")


def test_an_unfinished_sign_in_does_not_go_to_our_pages(
    world: World, secret: bytes
) -> None:
    """Nor the other way: each one finishes what it started."""
    there = password(world).json()["auth_session"]
    browser = world.browser()
    browser.cookies.set("__Host-attempt", there)
    assert browser.get("/second-factor").headers["location"] == "/sign-in"

    other = world.browser()
    other.submit("/sign-in", email=ME, password=PASSWORD)
    here = other.cookies["__Host-attempt"]
    answer = ask(world, auth_session=here, otp=world.code(secret))
    assert error(answer) == (400, "invalid_session")


def test_the_codes_have_the_limit_of_our_pages(world: World, secret: bytes) -> None:
    session = password(world).json()["auth_session"]
    answers = [
        ask(world, auth_session=session, otp="000000").status_code for _ in range(12)
    ]
    assert 429 in answers
    assert ask(world, auth_session=session, otp=world.code(secret)).status_code == 429


def test_an_account_that_was_disabled_meanwhile(world: World, secret: bytes) -> None:
    session = password(world).json()["auth_session"]
    world.admin("disable", ME)
    answer = ask(world, auth_session=session, otp=world.code(secret))
    assert answer.status_code == 400
    with world.service.sessions() as db:
        kept = db.scalars(select(Attempt.purpose)).all()
    assert "authorization_code" not in answer.json()
    assert set(kept) <= {"challenge"}


# --- what only our pages can do ---


def test_a_factor_that_is_missing_is_added_on_our_pages(world: World) -> None:
    world.open_account(BOSS, PASSWORD, "--administrator")
    assert error(password(world, BOSS)) == (403, "redirect_to_web")
    assert error(password(world, acr_values="mfa")) == (403, "redirect_to_web")
    assert count_sessions(world) == 0


@pytest.mark.parametrize(
    "asked", [{"prompt": "consent"}, {"prompt": "none"}, {"id_token_hint": "a"}]
)
def test_what_is_not_done_there_goes_to_our_pages(
    world: World, asked: dict[str, str]
) -> None:
    assert error(password(world, **asked)) == (403, "redirect_to_web")
    assert events(world, "sign-in") == []


# --- the sign-up ---


def person(world: World, path: str, client: str = "ours", **values: str) -> Any:
    values = {"client_address": HERE, "user_agent": FIREFOX, **values}
    return world.call(f"/authorize-challenge/{path}", client, **values)


def token_sent(world: World) -> str:
    """In the link of the last email, that leads to the page of the application."""
    world.deliver()
    found = re.search(rf"{re.escape(PAGE)}#token=(\S+)", world.mailbox.messages[-1][2])
    assert found, world.mailbox.messages[-1]
    return found[1]


def test_an_account_is_opened_from_the_page(world: World) -> None:
    asked = person(world, "sign-up", email=NEW)
    assert (asked.status_code, asked.json()) == (200, {})
    token = token_sent(world)
    # Looking uses nothing.
    for _ in range(2):
        assert person(world, "link", token=token).json()["email"] == NEW
    weak = person(world, "link", token=token, password="short")
    assert error(weak) == (400, "weak_password")
    done = person(world, "link", token=token, password=SENTENCE)
    assert done.status_code == 200, done.text
    assert events(world, "account-opened")[-1].address == HERE

    # The browser that opened the email is known.
    count = len(world.mailbox.messages)
    known = done.json()["known_browser"]
    assert password(world, NEW, SENTENCE, known_browser=known).status_code == 200
    world.deliver()
    assert len(world.mailbox.messages) == count
    assert error(person(world, "link", token=token)) == (400, "invalid_link")


def test_only_the_email_says_that_an_account_exists(world: World) -> None:
    answers = [person(world, "sign-up", email=email) for email in (NEW, ME)]
    assert {(one.status_code, one.text) for one in answers} == {(200, "{}")}
    world.deliver()
    texts = {to: text for to, _, text in world.mailbox.messages}
    assert "#token=" in texts[NEW]
    assert "token=" not in texts[ME]


def test_the_emails_have_the_limits_of_our_pages(world: World) -> None:
    browser = world.browser(HERE)
    browser.submit("/sign-up", email=NEW)
    answers = [person(world, "sign-up", email=NEW).status_code for _ in range(3)]
    assert answers == [200, 200, 429]


def test_a_link_of_our_pages_still_leads_to_them(world: World) -> None:
    world.browser().submit("/sign-up", email=NEW)
    world.deliver()
    assert "/link?token=" in world.mailbox.messages[-1][2]


def test_a_link_for_something_else_is_not_used_there(world: World) -> None:
    world.browser().submit("/recover", email=ME)
    world.deliver()
    token = world.last_link(ME).rpartition("token=")[2]
    before = world.account().password
    answer = person(world, "link", token=token, password=SENTENCE)
    assert error(answer) == (400, "invalid_link")
    assert world.account().password == before


def test_nobody_signs_up_when_it_is_closed(make_world: Callable[..., World]) -> None:
    known = clients()
    known["ours"] = replace(
        known["ours"], authorization_challenge=True, sign_up_uri=PAGE
    )
    closed = make_world(clients=known, sign_up=False)
    assert error(person(closed, "sign-up", email=NEW)) == (403, "redirect_to_web")


@pytest.mark.parametrize("path", ["sign-up", "link"])
def test_the_sign_up_is_for_the_same_applications(world: World, path: str) -> None:
    refused = person(world, path, "app", email=NEW, token="a")
    assert error(refused) == (400, "unauthorized_client")
    without = world.call(f"/authorize-challenge/{path}", "ours", email=NEW, token="a")
    assert error(without) == (400, "invalid_request")


def test_what_is_not_an_address_is_said(world: World) -> None:
    assert error(person(world, "sign-up", email="new")) == (400, "invalid_email")
