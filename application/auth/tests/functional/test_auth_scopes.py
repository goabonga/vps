# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The scopes that a service declares, and what an application gets of them."""

import re
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from auth_world import API, TOOL, World, authorize, clients
from sqlalchemy import update

from vps_auth.applications import Applications
from vps_auth.models import Grant
from vps_auth.protocol.clients import DEVICE_GRANT, SCOPES, Client, allowed, digest

READ, WRITE = "Read your links", "Add <links>, and remove them"
ASKED = f"openid roles {API}:read {API}:write"


def world_clients(**changed: Any) -> dict[str, Client]:
    """The API declares two scopes. The three applications may ask for both."""
    known = clients()
    offered = changed.pop("offered", (("read", READ), ("write", WRITE)))
    known[API] = replace(known[API], service_scopes=offered)
    known["other"] = Client("other", "Other", digest("o" * 32), frozenset())
    for name in ("app", "ours", TOOL):
        audiences = (API, "other") if name == "app" else (API,)
        scopes = changed.get("scopes", {f"{API}:read", f"{API}:write"})
        known[name] = replace(
            known[name], audiences=audiences, scopes=frozenset({*SCOPES, *scopes})
        )
    return known


@pytest.fixture
def known(make_world: Callable[..., World]) -> tuple[World, Applications]:
    found = Applications(world_clients())
    world = make_world(clients=found)
    world.open_account()
    return world, found


def seen(world: World, token: str, caller: str = API) -> str:
    answer = world.call("/introspect", caller, token=token).json()
    scope: str = answer["scope"] if answer["active"] else "inactive"
    return scope


def change(found: Applications, **changed: Any) -> None:
    found.known = found.declared = world_clients(**changed)


def test_who_accepts_reads_what_it_allows(known: tuple[World, Applications]) -> None:
    world, _ = known
    browser = world.signed_in()
    where = browser.get(authorize("app", scope=ASKED)).headers["location"]
    page = browser.get(where).text
    assert READ in page
    # As it is written, and never as HTML.
    assert "Add &lt;links&gt;, and remove them" in page
    answer = browser.submit("/consent", where, answer="accept")
    code = re.search(r"code=([\w-]+)", answer.headers["location"])
    assert code
    tokens = world.exchange(code[1], "app").json()
    assert tokens["scope"].split() == [f"{API}:read", f"{API}:write", "openid", "roles"]
    assert seen(world, tokens["access_token"]).split() == tokens["scope"].split()


def test_only_what_is_asked_and_accepted_is_given(
    known: tuple[World, Applications],
) -> None:
    world, _ = known
    browser = world.signed_in()
    first = authorize("app", scope=f"openid {API}:read")
    where = browser.get(first).headers["location"]
    assert WRITE.split()[0] not in browser.get(where).text.split("services")[1]
    browser.submit("/consent", where, answer="accept")
    # Accepted: nobody is asked again. For one more, they are.
    assert "code=" in browser.get(first).headers["location"]
    second = browser.get(authorize("app", scope=ASKED)).headers["location"]
    assert second.startswith("/consent?")


@pytest.mark.parametrize("scope", ["other:read", f"{API}:delete", f"{API}:", ":read"])
def test_an_unknown_scope_is_not_given(
    known: tuple[World, Applications], scope: str
) -> None:
    world, _ = known
    tokens = world.tokens(world.signed_in(), scope=f"openid {scope}")
    assert tokens["scope"] == "openid"


def test_a_service_only_sees_its_own_scopes(known: tuple[World, Applications]) -> None:
    world, found = known
    offered = replace(found.known["other"], service_scopes=(("do", "Do things"),))
    app = found.known["app"]
    app = replace(app, first_party=True, scopes=app.scopes | {"other:do"})
    found.known = found.declared = {**found.known, "other": offered, "app": app}
    asked = f"openid {API}:read other:do"
    token = world.tokens(world.signed_in(), "app", scope=asked)["access_token"]
    assert seen(world, token) == f"{API}:read openid"
    assert seen(world, token, "app") == f"{API}:read openid other:do"


def test_what_is_not_declared_any_more_stops(known: tuple[World, Applications]) -> None:
    world, found = known
    tokens = world.tokens(world.signed_in(), scope=ASKED)
    assert f"{API}:write" in seen(world, tokens["access_token"])
    change(found, offered=(("read", READ),))
    assert seen(world, tokens["access_token"]) == f"{API}:read openid roles"
    assert world.refresh(tokens["refresh_token"]).json()["scope"] == (
        f"{API}:read openid roles"
    )
    # The same, when the application may not ask for it any more.
    change(found, scopes={f"{API}:write"})
    assert seen(world, tokens["access_token"]) == f"{API}:write openid roles"


def test_a_scope_goes_with_its_service(known: tuple[World, Applications]) -> None:
    """The token is not for this service: its scopes say nothing about it either."""
    world, _ = known
    tokens = world.tokens(world.signed_in(), scope=ASKED)
    with world.service.sessions.begin() as db:
        db.execute(update(Grant).values(audiences=[]))
    again = world.refresh(tokens["refresh_token"]).json()
    assert again["scope"] == "openid roles"


def test_a_page_that_changed_accepts_nothing(known: tuple[World, Applications]) -> None:
    world, found = known
    browser = world.signed_in()
    where = browser.get(authorize("app", scope=ASKED)).headers["location"]
    page = browser.get(where).text
    form = dict(re.findall(r'type="hidden" name="(\w+)" value="([^"]*)"', page))
    form["request"] = form["request"].replace("&amp;", "&")
    change(found, offered=(("read", "Read everything"), ("write", WRITE)))
    answer = browser.send_form("/consent", **form, answer="accept")
    assert answer.status_code == 409
    assert "Read everything" in answer.text


def test_a_device_gets_what_the_page_showed(known: tuple[World, Applications]) -> None:
    world, found = known
    asked = world.call("/device_authorization", TOOL, scope=ASKED).json()
    change(found, offered=(("read", READ),))
    browser = world.signed_in()
    page = browser.submit("/device", user_code=asked["user_code"])
    assert READ in page.text
    assert "remove them" not in page.text
    form = dict(re.findall(r'type="hidden" name="(\w+)" value="([^"]*)"', page.text))
    browser.send_form("/device/answer", **form, answer="accept")
    # Declared again: nobody accepted it for this device.
    change(found)
    got = world.call(
        "/token", TOOL, grant_type=DEVICE_GRANT, device_code=asked["device_code"]
    )
    assert got.json()["scope"] == f"{API}:read openid roles"


@pytest.mark.parametrize(
    "wrong",
    [
        {"service_scopes": (("Read", "a"),)},
        {"service_scopes": (("read", ""),)},
        {"service_scopes": (("read", "a" * 121),)},
        {"service_scopes": (("read", "a\nb"),)},
        {"scopes": frozenset({"openid", f"{API}:read"})},
        {"scopes": frozenset({"admin"})},
        {
            "service_scopes": (("read", "a"),),
            "redirect_uris": frozenset({"https://a.b"}),
        },
    ],
)
def test_what_is_declared_is_checked(wrong: dict[str, Any]) -> None:
    values = {"id": "a", "name": "A", "secret_digest": "", "redirect_uris": frozenset()}
    with pytest.raises(ValueError, match=r"^a: "):
        Client(**{**values, **wrong})


def test_a_service_that_is_gone_allows_nothing() -> None:
    known = world_clients()
    asked = [f"{API}:read", "openid"]
    assert allowed(known["ours"], known, asked) == asked
    del known[API]
    assert allowed(known["ours"], known, asked) == ["openid"]
