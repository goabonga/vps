# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The second factor, when something requires it."""

from collections.abc import Callable
from dataclasses import replace
from typing import Any
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from auth_world import (
    API,
    ME,
    PASSWORD,
    Browser,
    World,
    authorize,
    request_in,
    returned,
)

from vps_auth.models import SignIn
from vps_auth.protocol.clients import digest

BOSS = "boss@mail.test"


def demand(world: World, name: str) -> None:
    clients: Any = world.service.settings.clients
    clients[name] = replace(clients[name], second_factor=True)


def claims_in(token: str) -> dict[str, Any]:
    found: dict[str, Any] = jwt.decode(token, options={"verify_signature": False})
    return found


def enter(world: World, email: str) -> tuple[Browser, str]:
    browser = world.browser()
    answer = browser.submit("/sign-in", email=email, password=PASSWORD)
    return browser, answer.headers["location"]


@pytest.mark.parametrize("name", ["ours", API])
def test_an_application_that_requires_a_factor_waits_for_it(
    world: World, name: str
) -> None:
    """Also when it is the API that receives its tokens which requires it."""
    demand(world, name)
    browser = world.signed_in()
    path = authorize()
    assert returned(browser.get(path + "&prompt=none"))["error"] == (
        "interaction_required"
    )
    led = browser.get(path)
    page = led.headers["location"]
    assert urlsplit(page).path == "/factor"
    shown = browser.get(page).text
    assert "Add a second factor" in shown
    assert "Ours" in shown

    # The request goes through the pages, up to the application.
    request = request_in(led)
    secret_page = f"/account/authenticator?{urlsplit(page).query}"
    text = browser.get(secret_page).text
    secret = world.read_secret(text)
    answer = browser.submit(
        "/account/authenticator", secret_page, code=world.code(secret)
    )
    # The page made another secret when it was opened again: the first one is refused.
    assert answer.status_code == 400
    secret = world.read_secret(answer.text)
    csrf = answer.text.partition('name="csrf" value="')[2][:64]
    answer = browser.send_form(
        "/account/authenticator", csrf=csrf, request=request, code=world.code(secret)
    )
    assert "/authorize?" in answer.text
    code = returned(browser.get(f"/authorize?{request}"))["code"]
    tokens = world.exchange(code).json()
    assert claims_in(tokens["id_token"])["acr"] == "mfa"
    assert world.is_active(tokens["access_token"])


def test_a_rule_that_changes_counts_at_once(world: World) -> None:
    tokens = world.tokens(world.signed_in())
    assert world.is_active(tokens["access_token"])
    demand(world, "ours")
    assert not world.is_active(tokens["access_token"])
    assert world.refresh(tokens["refresh_token"]).json()["error"] == "invalid_grant"


def test_an_administrator_always_needs_a_factor(world: World) -> None:
    world.open_account(BOSS, PASSWORD, "--administrator")
    browser, where = enter(world, BOSS)
    assert where == "/factor"
    assert urlsplit(browser.get(authorize()).headers["location"]).path == "/factor"
    world.add_totp(browser)
    assert world.tokens(browser)
    answer = browser.submit("/account/authenticator/remove", "/account")
    assert (answer.status_code, "add another one" in answer.text) == (400, True)
    assert world.account(BOSS).totp is not None


def test_everybody_needs_a_factor_when_the_settings_say_so(
    make_world: Callable[..., World],
) -> None:
    world = make_world(second_factor=True)
    world.open_account()
    browser, where = enter(world, ME)
    assert where == "/factor"
    world.add_totp(browser)
    assert "code" in returned(browser.get(authorize()))


def test_the_last_factor_stays_while_an_application_needs_it(world: World) -> None:
    demand(world, "ours")
    browser = world.signed_in()
    world.add_totp(browser)
    world.tokens(browser)
    answer = browser.submit("/account/authenticator/remove", "/account")
    assert "Ours needs a second factor" in answer.text
    # Without anything open in this application, nobody needs it any more.
    browser.submit("/account/sign-out", "/account")
    world.clock.advance(minutes=1)
    browser = world.browser()
    browser.submit("/sign-in", email=ME, password=PASSWORD)
    browser.submit("/second-factor", code=world.codes[0])
    answer = browser.submit("/account/authenticator/remove", "/account")
    assert answer.headers["location"] == "/account"
    assert world.account().totp is None


def test_a_session_opened_by_a_password_alone_is_not_enough(world: World) -> None:
    """A new factor ends them. Each page checks it too, in case one is left."""
    owner = world.signed_in()
    world.add_totp(owner)
    old, now = world.browser(), world.service.now()
    with world.service.sessions.begin() as db:
        db.add(
            SignIn(
                account_id=world.account().id,
                digest=digest("left"),
                methods=["pwd"],
                address="",
                browser="",
                **dict.fromkeys(("authenticated_at", "created_at", "seen_at"), now),
            )
        )
    old.cookies.set("__Host-session", "left")
    demand(world, "ours")
    assert urlsplit(old.get(authorize()).headers["location"]).path == "/sign-in"
    # It cannot change what is sensitive either, even if it is recent.
    answer = old.submit("/account/authenticator/remove", "/account")
    assert answer.headers["location"] == "/sign-in"
    assert world.account().totp is not None
    form = {"current": PASSWORD, "password": "another long sentence"}
    answer = old.submit("/account/password", "/account", **form)
    assert answer.headers["location"] == "/sign-in"
    assert owner.get("/account").status_code == 200


def test_a_factor_that_goes_away_ends_what_needed_it(world: World) -> None:
    """Nobody goes around the rule by losing everything: a command, that is told."""
    demand(world, "ours")
    browser = world.signed_in()
    world.add_totp(browser)
    token = world.tokens(browser)["access_token"]
    world.admin("reset-factors", ME)
    assert not world.is_active(token)
    assert "removed by who administers" in world.mailbox.messages[-1][2]
    browser = world.signed_in()
    assert urlsplit(browser.get(authorize()).headers["location"]).path == "/factor"


def test_an_application_can_ask_for_a_factor(world: World) -> None:
    """OpenID Connect Core, 3.1.2.1: the first class that is known is the preferred one."""
    browser = world.signed_in()
    plain = world.tokens(browser, acr_values="mfa pwd")
    assert claims_in(plain["id_token"])["acr"] == "pwd"
    led = browser.get(authorize(acr_values="unknown mfa"))
    assert urlsplit(led.headers["location"]).path == "/factor"
    # What was asked stays in the request that comes back.
    assert parse_qs(request_in(led))["acr_values"] == ["unknown mfa"]
    world.add_totp(browser)
    tokens = world.tokens(browser, acr_values="unknown mfa")
    assert claims_in(tokens["id_token"])["acr"] == "mfa"
    found = world.call("/introspect", API, token=tokens["access_token"]).json()
    assert found["acr"] == "mfa"
    assert found["auth_time"] == int(world.clock.moment)


def test_a_new_factor_ends_the_sessions_of_a_password_alone(world: World) -> None:
    """Whoever had the password before does not stay beside the owner."""
    thief, owner = world.signed_in(), world.signed_in()
    world.add_totp(owner)
    assert owner.get("/account").status_code == 200
    assert thief.get("/account").status_code == 303
    assert thief.get(authorize()).headers["location"].startswith("/sign-in")


def test_the_consent_does_not_go_around_the_factor(world: World) -> None:
    browser = world.signed_in()
    csrf = browser.get("/account").text.partition('name="csrf" value="')[2][:64]
    demand(world, "ours")
    for address in (authorize("ours"), authorize("app", acr_values="mfa")):
        request = address.partition("?")[2]
        form = {"csrf": csrf, "request": request, "answer": "accept"}
        led = browser.send_form("/consent", **form).headers["location"]
        assert led.startswith("/authorize?")
        assert browser.get(led).headers["location"].startswith("/factor")


def test_a_token_says_how_its_own_sign_in_was(world: World) -> None:
    """RFC 9470: what is proved later counts for what is given later."""
    browser = world.signed_in()
    first = world.tokens(browser)
    before = world.call("/introspect", API, token=first["access_token"]).json()
    world.clock.advance(minutes=1)
    world.add_totp(browser)
    again = world.refresh(first["refresh_token"]).json()
    for token in (first["access_token"], again["access_token"]):
        found = world.call("/introspect", API, token=token).json()
        assert (found["acr"], found["auth_time"]) == ("pwd", before["auth_time"])
    assert claims_in(again["id_token"])["acr"] == "pwd"
    later = world.tokens(browser)["access_token"]
    assert world.call("/introspect", API, token=later).json()["acr"] == "mfa"
    # A rule that comes later wants a new token too, that the session gives without a page.
    demand(world, API)
    assert not world.is_active(first["access_token"])
    assert world.is_active(later)
