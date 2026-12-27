# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The personal access tokens: made by a person for a program, and checked at each use."""

import json
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Any

import pytest
from auth_world import API, ME, OURS, PASSWORD, Browser, World
from sqlalchemy import select

from vps_auth import personal_tokens
from vps_auth.background import clean
from vps_auth.models import Event, PersonalToken
from vps_auth.protocol.clients import digest

NEW = "another long sentence"


def ask(browser: Browser, **values: str) -> Any:
    chosen = {"name": "backup", "days": "30", "scope.read": "yes", "audience": API}
    return browser.submit("/account/tokens", **{**chosen, **values})


def make(browser: Browser, **values: str) -> str:
    answer = ask(browser, **values)
    found = re.search(r"vps_pat_\w+", answer.text)
    assert found, answer.text
    return found[0]


def check(world: World, token: str, caller: str = API) -> dict[str, Any]:
    found: dict[str, Any] = world.call("/introspect", caller, token=token).json()
    return found


def give_role(world: World) -> None:
    world.admin("group", "create", "writers")
    world.admin("group", "give", "writers", API, "editor")
    world.admin("group", "add", "writers", ME)


def test_a_service_learns_what_a_token_can_do(world: World) -> None:
    give_role(world)
    browser = world.signed_in()
    token = make(browser, **{"role.editor": "yes"})
    found = check(world, token)

    assert found["active"] is True
    assert (found["sub"], found["aud"]) == (str(world.account().id), [API])
    assert (found["scope"], found["roles"]) == ("read", ["editor"])
    assert found["exp"] - found["iat"] == 30 * 86400
    assert found["personal_token"] is True
    assert ME not in json.dumps(found)
    # Shown once, kept as a hash, and told by email without it.
    account = browser.get("/account").text
    assert "backup" in account
    assert token not in account
    with world.service.sessions() as db:
        kept = db.scalars(select(PersonalToken)).one()
        assert kept.digest == digest(token)
        assert kept.used_at is not None
        assert "personal-token-made" in db.scalars(select(Event.kind)).all()
    assert "personal token was made" in world.mailbox.messages[-1][2]
    assert token not in str(world.mailbox.messages)


def test_a_token_is_for_one_service(world: World) -> None:
    token = make(world.signed_in())
    for caller in ("ours", "app"):
        assert check(world, token, caller) == {"active": False}
    clients: Any = world.service.settings.clients
    clients["app"] = replace(clients["app"], personal_tokens=True)
    assert check(world, token, "app") == {"active": False}
    # The service stops accepting them: the ones that exist stop too.
    clients[API] = replace(
        clients[API], personal_tokens=False, token_scopes=frozenset()
    )
    assert check(world, token) == {"active": False}


def test_a_token_opens_nothing_of_the_provider(world: World) -> None:
    token = make(world.signed_in())
    header = {"Authorization": f"Bearer {token}"}
    stranger = world.browser()
    assert stranger.get("/userinfo", headers=header).status_code == 401
    for path in ("/account", "/account/tokens"):
        assert stranger.get(path, headers=header).headers["location"] == "/sign-in"
        stranger.cookies.set("__Host-session", token)
        assert stranger.get(path).headers["location"] == "/sign-in"
        stranger.cookies.clear()
    assert world.refresh(token).json()["error"] == "invalid_grant"
    assert world.call("/revoke", API, token=token).status_code == 200
    assert check(world, token)["active"]


@pytest.mark.parametrize(
    "change",
    [
        ("group", "remove", "writers", ME),
        ("group", "take", "writers", API, "editor"),
        ("group", "delete", "writers"),
    ],
)
def test_a_token_never_has_more_than_its_owner(
    world: World, change: tuple[str, ...]
) -> None:
    give_role(world)
    token = make(world.signed_in(), **{"role.editor": "yes"})
    world.admin(*change)
    assert check(world, token)["roles"] == []


def test_a_token_never_has_more_than_what_was_chosen(world: World) -> None:
    """A role that its owner gets later is not for it."""
    token = make(world.signed_in())
    give_role(world)
    found = check(world, token)
    assert (found["scope"], found["roles"]) == ("read", [])


@pytest.mark.parametrize("command", ["disable", "delete", "sign-out"])
def test_a_command_stops_the_tokens(world: World, command: str) -> None:
    token = make(world.signed_in())
    world.admin(command, ME)
    assert check(world, token) == {"active": False}


@pytest.mark.parametrize("how", ["change", "recovery"])
def test_a_new_password_removes_the_tokens(world: World, how: str) -> None:
    browser = world.signed_in()
    token = make(browser)
    if how == "change":
        browser.submit("/account/password", "/account", current=PASSWORD, password=NEW)
    else:
        browser.submit("/recover", email=ME)
        found = re.search(r"/link\?token=\S+", world.mailbox.messages[-1][2])
        assert found
        browser.submit("/link", found[0], password=NEW)
    assert check(world, token) == {"active": False}


def test_the_end_of_the_sessions_keeps_the_tokens(world: World) -> None:
    """The page says so: a program must not stop because somebody signs out."""
    browser = world.signed_in()
    token = make(browser)
    assert "Ending your sessions does not" in browser.get("/account").text
    browser.submit("/account/sessions", "/account", session="others")
    browser.submit("/account/sign-out", "/account")
    assert check(world, token)["active"]


def test_a_token_is_removed_by_its_owner_only(world: World) -> None:
    world.open_account("friend@mail.test")
    browser, other = world.signed_in(), world.signed_in("friend@mail.test")
    token, second = make(browser), make(browser, name="another")
    with world.service.sessions() as db:
        identifier = db.scalars(
            select(PersonalToken.id).where(PersonalToken.digest == digest(token))
        ).one()
    for somebody, active in ((other, True), (browser, False)):
        somebody.submit("/account/tokens/remove", "/account", token=str(identifier))
        assert check(world, token)["active"] is active
    other.submit("/account/tokens/remove", "/account", token="all")
    assert check(world, second)["active"]
    browser.submit("/account/tokens/remove", "/account", token="all")
    assert not check(world, second)["active"]


def test_a_token_ends(world: World) -> None:
    browser = world.signed_in()
    token = make(browser, days="1")
    world.clock.advance(days=1)
    assert check(world, token) == {"active": False}
    clean(world.service, world.public.state.keyring)
    with world.service.sessions() as db:
        assert db.scalars(select(PersonalToken)).all() == []


@pytest.mark.parametrize(
    "values",
    [
        {"days": "91"},
        {"days": "0"},
        {"days": "-1"},
        {"days": "\u0663"},
        {"days": ""},
        {"name": " "},
        {"name": "a" * 61},
        {"name": "a\nb"},
        {"audience": "app"},
        {"audience": "unknown"},
        {"scope.admin": "yes"},
        # A role that exists, but that this person does not have.
        {"role.editor": "yes"},
    ],
)
def test_what_cannot_be_given_is_refused(world: World, values: dict[str, str]) -> None:
    answer = ask(world.signed_in(), **values)
    assert answer.status_code == 400
    assert "vps_pat_" not in answer.text


def test_a_token_needs_a_recent_sign_in_and_the_factor(world: World) -> None:
    browser, old = world.signed_in(), world.signed_in()
    world.clock.advance(minutes=11)
    assert browser.get("/account/tokens").headers["location"] == "/sign-in"
    browser.submit("/sign-in", email=ME, password=PASSWORD)
    world.add_totp(browser)
    assert make(browser)
    # Signed in at the same moment, but by a password alone.
    old.cookies.clear()
    old.submit("/sign-in", email=ME, password=PASSWORD)
    assert old.get("/account/tokens").headers["location"] == "/sign-in"


def test_a_token_follows_the_rule_of_the_second_factor(world: World) -> None:
    browser = world.signed_in()
    token = make(browser)
    clients: Any = world.service.settings.clients
    clients[API] = replace(clients[API], second_factor=True)
    assert check(world, token) == {"active": False}
    assert "needs a second factor" in ask(browser).text
    world.add_totp(browser)
    assert check(world, token)["active"]


def test_the_number_of_tokens_is_bounded(world: World) -> None:
    """Also for requests at the same time: the account is locked while it is counted."""
    browser = world.signed_in()
    for number in range(18):
        make(browser, name=f"token {number}")
    csrf = browser.get("/account").text.partition('name="csrf" value="')[2][:64]
    values = {"name": "one more", "days": "1", "scope.read": "yes", "audience": API}
    jar = dict(browser.cookies)

    def one(_: int) -> int:
        other = world.browser()
        for name, value in jar.items():
            other.cookies.set(name, value)
        return int(other.send_form("/account/tokens", csrf=csrf, **values).status_code)

    with ThreadPoolExecutor(6) as pool:
        answers = sorted(pool.map(one, range(6)))
    assert answers == [200, 200, 400, 400, 400, 400]


def test_no_service_accepts_them_by_default(
    make_world: Callable[..., World],
) -> None:
    world = make_world()
    clients: Any = world.service.settings.clients
    clients[API] = replace(
        clients[API], personal_tokens=False, token_scopes=frozenset()
    )
    world.open_account()
    browser = world.signed_in()
    assert "Personal tokens" not in browser.get("/account").text
    assert ask_plain(browser).status_code == 400


def ask_plain(browser: Browser) -> Any:
    csrf = browser.get("/account").text.partition('name="csrf" value="')[2][:64]
    values = {"csrf": csrf, "audience": API, "name": "a", "days": "1"}
    return browser.send_form("/account/tokens", **values)


def test_a_mistyped_token_is_known_without_the_database() -> None:
    token = personal_tokens.new()
    assert personal_tokens.is_one(token)
    assert len({personal_tokens.new() for _ in range(100)}) == 100
    changed = token[:20] + ("a" if token[20] != "a" else "b") + token[21:]
    for wrong in (changed, token + "a", token[:-1], token.lower(), "vps_pat_", OURS):
        assert not personal_tokens.is_one(wrong)


def test_an_account_that_is_enabled_again_has_no_token_left(world: World) -> None:
    token = make(world.signed_in())
    world.admin("disable", ME)
    world.admin("enable", ME)
    assert check(world, token) == {"active": False}
