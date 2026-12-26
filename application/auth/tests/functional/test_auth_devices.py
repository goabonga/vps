# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The sign-in of a program without a browser (RFC 8628)."""

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Any
from urllib.parse import urlsplit

import pytest
from auth_world import (
    API,
    ISSUER,
    ME,
    PASSWORD,
    SECRETS,
    TOOL,
    WRITTEN,
    Browser,
    World,
    authorize,
)
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from vps_auth import devices
from vps_auth.background import clean
from vps_auth.models import DeviceRequest, Event, SignIn
from vps_auth.protocol.clients import DEVICE_GRANT, digest

SCOPE = "openid email roles"


def start(world: World, **values: str) -> dict[str, Any]:
    answer = world.call("/device_authorization", TOOL, **{"scope": SCOPE, **values})
    assert answer.status_code == 200, answer.text
    found: dict[str, Any] = answer.json()
    return found


def poll(world: World, asked: dict[str, Any], client: str = TOOL) -> Any:
    values = {"grant_type": DEVICE_GRANT, "device_code": asked["device_code"]}
    return world.call("/token", client, **values)


def error(world: World, asked: dict[str, Any]) -> str:
    answer = poll(world, asked)
    assert answer.status_code == 400
    return str(answer.json()["error"])


def look(browser: Browser, code: str) -> Any:
    return browser.submit("/device", user_code=code)


def answer(browser: Browser, code: str, what: str = "accept") -> Any:
    values = {**hidden(look(browser, code).text), "user_code": code, "answer": what}
    return browser.send_form("/device/answer", **values)


def hidden(page: str) -> dict[str, str]:
    return dict(re.findall(r'type="hidden" name="(\w+)" value="([^"]*)"', page))


def connected(world: World, browser: Browser) -> dict[str, Any]:
    asked = start(world)
    assert "connected" in answer(browser, asked["user_code"]).text
    found: dict[str, Any] = poll(world, asked).json()
    assert "access_token" in found, found
    return found


def test_a_device_gets_its_tokens_once_it_is_accepted(world: World) -> None:
    asked = start(world)
    assert re.fullmatch(r"[B-Z]{4}-[B-Z]{4}", asked["user_code"])
    assert (asked["expires_in"], asked["interval"]) == (600, 5)
    assert asked["verification_uri"] == f"{ISSUER}/device"
    assert error(world, asked) == "authorization_pending"

    browser = world.signed_in()
    shown = look(browser, asked["user_code"].lower().replace("-", " "))
    assert "The tool" in shown.text
    assert ME in shown.text
    assert "Refuse if you did not start it" in shown.text
    # Whoever started it from elsewhere is seen: the client of the tests has no address.
    assert "not the address of this browser" in shown.text
    world.clock.advance(seconds=5)
    assert error(world, asked) == "authorization_pending"

    assert "connected" in answer(browser, asked["user_code"]).text
    world.clock.advance(seconds=5)
    tokens = poll(world, asked).json()
    assert world.is_active(tokens["access_token"])
    found = world.call("/introspect", API, token=tokens["access_token"]).json()
    assert (found["client_id"], found["sub"]) == (TOOL, str(world.account().id))
    # Once: the code is gone, and the tokens stay.
    world.clock.advance(seconds=5)
    assert error(world, asked) == "invalid_grant"
    assert world.is_active(tokens["access_token"])
    assert "The tool was accepted on a device" in world.mailbox.messages[-1][2]


def test_opening_the_link_accepts_nothing(world: World) -> None:
    """RFC 8628, 5.4: the person must see who asks, and answer."""
    asked = start(world)
    path = asked["verification_uri_complete"].removeprefix(ISSUER)
    stranger = world.browser()
    page = stranger.get(path).headers["location"]
    assert urlsplit(page).path == "/sign-in"
    entered = stranger.submit("/sign-in", page, email=ME, password=PASSWORD)
    # The code goes through the sign-in, and is only written in the form.
    assert entered.headers["location"] == path
    assert asked["user_code"] in stranger.get(path).text
    look(stranger, asked["user_code"])
    assert error(world, asked) == "authorization_pending"
    # Another site cannot answer in the name of the person.
    values = {"user_code": asked["user_code"], "answer": "accept"}
    forged = stranger.post("/device/answer", data=values, headers={"Origin": ISSUER})
    assert forged.status_code == 403


def test_a_device_that_was_refused_is_told(world: World) -> None:
    asked = start(world)
    browser = world.signed_in()
    assert "Nothing was connected" in answer(browser, asked["user_code"], "refuse").text
    assert error(world, asked) == "access_denied"
    world.clock.advance(seconds=5)
    assert error(world, asked) == "invalid_grant"
    assert look(browser, asked["user_code"]).status_code == 400
    with world.service.sessions() as db:
        assert "device-refused" in db.scalars(select(Event.kind)).all()


def test_a_code_ends(world: World) -> None:
    asked = start(world)
    world.clock.advance(minutes=5)
    browser = world.signed_in()
    world.clock.advance(minutes=4, seconds=59)
    assert look(browser, asked["user_code"]).status_code == 200
    world.clock.advance(seconds=1)
    assert look(browser, asked["user_code"]).status_code == 400
    assert error(world, asked) == "expired_token"


def test_a_device_that_asks_too_often_is_slowed_down(world: World) -> None:
    """RFC 8628, 3.5: each time, 5 seconds more."""
    asked = start(world)
    assert error(world, asked) == "authorization_pending"
    world.clock.advance(seconds=4)
    assert error(world, asked) == "slow_down"
    world.clock.advance(seconds=9)
    assert error(world, asked) == "slow_down"
    world.clock.advance(seconds=15)
    assert error(world, asked) == "authorization_pending"


def test_only_one_of_many_polls_gets_the_tokens(world: World) -> None:
    asked = start(world)
    answer(world.signed_in(), asked["user_code"])
    with ThreadPoolExecutor(12) as pool:
        answers = list(pool.map(lambda _: poll(world, asked), range(12)))
    assert sorted(item.status_code for item in answers) == [200] + [400] * 11


def test_only_one_answer_counts(world: World) -> None:
    """Two people, or twice the same button: there is one session."""
    asked = start(world)
    browser = world.signed_in()
    values = {**hidden(look(browser, asked["user_code"]).text), "answer": "accept"}
    cookies = dict(browser.cookies)

    def click(_: int) -> str:
        other = world.browser()
        for name, value in cookies.items():
            other.cookies.set(name, value)
        return str(other.send_form("/device/answer", **values).text)

    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(click, range(4)))
    assert sum("is connected" in text for text in answers) == 1
    with world.service.sessions() as db:
        opened = select(func.count()).select_from(SignIn).where(SignIn.device)
        assert db.scalar(opened) == 1


def test_the_page_names_what_the_device_can_call(world: World) -> None:
    shown = look(world.signed_in(), start(world)["user_code"]).text
    assert "<strong>The API</strong> (with the roles that you have there" in shown


def test_a_device_gets_what_its_page_said(world: World) -> None:
    """The service starts again with one more service while somebody reads the page."""
    asked, browser = start(world), world.signed_in()
    form = {**hidden(look(browser, asked["user_code"]).text), "answer": "accept"}
    declared: Any = world.service.settings.clients
    declared[TOOL] = replace(declared[TOOL], audiences=(API, "ours"))
    for changed in (form, {**form, "shown": ""}):
        again = browser.send_form("/device/answer", **changed)
        assert again.status_code == 409
        assert "has changed" in again.text and "<strong>Ours</strong>" in again.text
        assert error(world, asked) == "authorization_pending"
        world.clock.advance(seconds=10)
    form = {**hidden(again.text), "answer": "accept"}
    assert "connected" in browser.send_form("/device/answer", **form).text
    token = poll(world, asked).json()["access_token"]
    assert world.call("/introspect", "ours", token=token).json()["active"]


def test_a_code_cannot_be_guessed(world: World) -> None:
    browser = world.signed_in()
    asked = start(world)
    for _ in range(10):
        assert look(browser, "BCDF-BCDF").status_code == 400
    assert look(browser, asked["user_code"]).status_code == 429
    # Nor from one address, with several accounts.
    world.open_account("friend@mail.test")
    other = world.signed_in("friend@mail.test")
    for _ in range(10):
        look(other, "BCDF-BCDF")
    with world.service.sessions() as db:
        kept = db.scalars(select(DeviceRequest)).one()
        code = asked["user_code"].replace("-", "")
        assert code not in str(vars(kept))
        # A plain hash of so few letters would be found.
        assert digest(code) != kept.code


def test_the_session_of_a_device_ends_like_the_others(world: World) -> None:
    browser = world.signed_in()
    tokens = connected(world, browser)
    page = browser.get("/account").text
    assert "The tool" in page
    assert "Device, " in page
    browser.submit("/account/sessions", "/account", session="others")
    assert not world.is_active(tokens["access_token"])
    assert world.refresh(tokens["refresh_token"], TOOL).status_code == 400
    # The sign-out of the browser is not the one of the device.
    tokens = connected(world, browser)
    browser.submit("/account/sign-out", "/account")
    assert world.is_active(tokens["access_token"])


def test_a_refresh_token_of_a_device_works_once(world: World) -> None:
    """RFC 9700, 4.14.2: a client without a secret must have it."""
    tokens = connected(world, world.signed_in())
    following = world.refresh(tokens["refresh_token"], TOOL).json()
    assert world.is_active(following["access_token"])
    assert world.refresh(tokens["refresh_token"], TOOL).status_code == 400
    assert world.refresh(following["refresh_token"], TOOL).status_code == 400
    assert not world.is_active(following["access_token"])


def test_a_client_without_a_secret_has_one_grant_only(world: World) -> None:
    browser = world.signed_in()
    # Neither the browser flow, nor the tokens of the others.
    assert browser.get(authorize("ours", client_id=TOOL)).status_code == 400
    with TestClient(world.public, base_url=ISSUER, headers=WRITTEN) as caller:

        def call(path: str, **values: str) -> tuple[int, str]:
            done = caller.post(path, data={"client_id": TOOL, **values})
            return done.status_code, done.json().get("error", "")

        code = world.give_code(browser)
        assert call("/token", grant_type="authorization_code", code=code) == (
            400,
            "unauthorized_client",
        )
        refresh = world.tokens(browser)["refresh_token"]
        assert call("/token", grant_type="refresh_token", refresh_token=refresh) == (
            400,
            "invalid_grant",
        )
        assert call("/device_authorization", client_secret="a")[0] == 401
        # A client that has a secret must still show it, and has no device.
        assert caller.post("/token", data={"client_id": "ours"}).status_code == 401
        done = caller.post(
            "/device_authorization", data={"a": "b"}, auth=("ours", SECRETS["ours"])
        )
        assert done.json()["error"] == "unauthorized_client"
        asked = start(world)
        assert poll(world, asked, "ours").json()["error"] == "unauthorized_client"
    with TestClient(world.internal, base_url=ISSUER) as caller:
        values = {"client_id": TOOL, "token": "a"}
        assert caller.post("/introspect", data=values).status_code == 401


def test_a_device_only_gets_the_scopes_of_its_client(world: World) -> None:
    clients: Any = world.service.settings.clients
    clients[TOOL] = replace(clients[TOOL], scopes=frozenset({"roles"}))
    asked = start(world, scope="openid email roles unknown")
    answer(world.signed_in(), asked["user_code"])
    tokens = poll(world, asked).json()
    assert tokens["scope"] == "roles"
    assert "id_token" not in tokens
    refused = world.call("/device_authorization", TOOL, scope="email")
    assert refused.json()["error"] == "invalid_scope"


def test_a_device_follows_the_rule_of_the_second_factor(world: World) -> None:
    clients: Any = world.service.settings.clients
    clients[TOOL] = replace(clients[TOOL], second_factor=True)
    browser = world.signed_in()
    asked = start(world)
    led = look(browser, asked["user_code"]).headers["location"]
    assert urlsplit(led).path == "/factor"
    assert browser.get(led).status_code == 200
    world.add_totp(browser)
    # The page of the factor comes back to the code.
    assert browser.get(led).headers["location"] == (
        f"/device?user_code={asked['user_code']}"
    )
    answer(browser, asked["user_code"])
    token = poll(world, asked).json()["access_token"]
    assert world.is_active(token)
    world.admin("reset-factors", ME)
    assert not world.is_active(token)


def test_accepting_needs_a_recent_sign_in(world: World) -> None:
    browser = world.signed_in()
    world.clock.advance(minutes=11)
    asked = start(world)
    where = browser.get("/device").headers["location"]
    assert urlsplit(where).path == "/sign-in"
    entered = browser.submit("/sign-in", where, email=ME, password=PASSWORD)
    assert urlsplit(entered.headers["location"]).path == "/device"
    assert "connected" in answer(browser, asked["user_code"]).text


def test_a_device_that_never_comes_back_keeps_no_session(world: World) -> None:
    asked = start(world)
    answer(world.signed_in(), asked["user_code"])
    world.clock.advance(minutes=10)
    clean(world.service, world.public.state.keyring)
    with world.service.sessions() as db:
        assert db.scalars(select(DeviceRequest)).all() == []
        assert db.scalars(select(SignIn).where(SignIn.device)).all() == []


def test_a_session_that_ended_before_the_tokens_gives_none(world: World) -> None:
    asked = start(world)
    browser = world.signed_in()
    answer(browser, asked["user_code"])
    world.admin("disable", ME)
    assert error(world, asked) == "access_denied"


def test_the_requests_of_an_address_are_counted(world: World) -> None:
    for _ in range(devices.START_ADDRESS.most):
        start(world)
    refused = world.call("/device_authorization", TOOL, scope=SCOPE)
    assert (refused.status_code, refused.json()["error"]) == (429, "slow_down")


@pytest.mark.parametrize("typed", ["", "a", "BCDF-GHJ", "BCDF-GHJA", "é" * 8, "%00"])
def test_what_is_not_a_code_is_refused(world: World, typed: str) -> None:
    assert look(world.signed_in(), typed).status_code == 400


def test_the_discovery_names_it_only_when_a_client_has_it(world: World) -> None:
    """RFC 8628, 4."""
    path = "/.well-known/openid-configuration"
    found = world.browser().get(path).json()
    assert found["device_authorization_endpoint"] == f"{ISSUER}/device_authorization"
    assert DEVICE_GRANT in found["grant_types_supported"]
    clients: Any = world.service.settings.clients
    del clients[TOOL]
    found = world.browser().get(path).json()
    assert "device_authorization_endpoint" not in found
    assert DEVICE_GRANT not in found["grant_types_supported"]
    assert "none" not in found["token_endpoint_auth_methods_supported"]
