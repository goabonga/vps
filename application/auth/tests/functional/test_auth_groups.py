# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The groups, and the roles that they give in one application."""

import json
from dataclasses import replace
from typing import Any

import jwt
import pytest
from auth_world import API, ME, PASSWORD, World
from sqlalchemy import select

from vps_auth.models import Event, Group, Membership


def join(world: World, name: str, application: str, role: str, email: str = ME) -> None:
    world.admin("group", "create", name)
    world.admin("group", "give", name, application, role)
    world.admin("group", "add", name, email)


def roles(world: World, token: str, caller: str = API) -> Any:
    found = world.call("/introspect", caller, token=token).json()
    assert found["active"], found
    return found["roles"]


def test_an_application_only_learns_its_own_roles(world: World) -> None:
    join(world, "writers", API, "editor")
    join(world, "owners", "ours", "owner")
    browser = world.signed_in()
    tokens = world.tokens(browser)
    token = tokens["access_token"]

    assert roles(world, token) == ["editor"]
    assert roles(world, token, "ours") == ["owner"]
    header = {"Authorization": f"Bearer {token}"}
    assert browser.get("/userinfo", headers=header).json()["roles"] == ["owner"]
    # Whoever holds a token can read it: it names neither a role, nor a group, nor an email.
    for name in ("access_token", "id_token"):
        claims = jwt.decode(tokens[name], options={"verify_signature": False})
        assert not {"roles", "groups", "email"} & set(claims)
    assert "writers" in browser.get("/account").text


@pytest.mark.parametrize(
    "change",
    [
        ("remove", "writers", ME),
        ("take", "writers", API, "editor"),
        ("delete", "writers"),
    ],
)
def test_a_role_that_was_taken_away_is_gone_at_once(
    world: World, change: tuple[str, ...]
) -> None:
    join(world, "writers", API, "editor")
    token = world.tokens(world.signed_in())["access_token"]
    assert roles(world, token) == ["editor"]
    world.admin("group", *change)
    assert roles(world, token) == []


def test_two_groups_that_give_the_same_role(world: World) -> None:
    join(world, "writers", API, "editor")
    join(world, "chiefs", API, "editor")
    world.admin("group", "give", "chiefs", API, "reader")
    token = world.tokens(world.signed_in())["access_token"]
    assert roles(world, token) == ["editor", "reader"]
    world.admin("group", "delete", "writers")
    assert roles(world, token) == ["editor", "reader"]


def test_a_role_that_is_not_declared_any_more_gives_nothing(world: World) -> None:
    join(world, "writers", API, "editor")
    token = world.tokens(world.signed_in())["access_token"]
    clients: Any = world.service.settings.clients
    clients[API] = replace(clients[API], roles=frozenset({"reader"}))
    assert roles(world, token) == []
    # It can still be taken back.
    world.admin("group", "take", "writers", API, "editor")


def test_the_administrator_has_no_role_in_the_applications(world: World) -> None:
    world.open_account("boss@mail.test", PASSWORD, "--administrator")
    browser = world.browser()
    browser.submit("/sign-in", email="boss@mail.test", password=PASSWORD)
    world.add_totp(browser)
    assert roles(world, world.tokens(browser)["access_token"]) == []


def test_the_commands_of_the_groups(world: World) -> None:
    join(world, "writers", API, "editor")
    world.admin("group", "add", "writers", ME)
    assert json.loads(world.admin("group", "list")) == [
        {"name": "writers", "roles": ["api: editor"], "members": [ME]}
    ]
    assert json.loads(world.admin("show", ME))["groups"] == ["writers"]
    for wrong in (
        ("create", "writers"),
        ("create", "Not a name"),
        ("give", "unknown", API, "editor"),
        ("give", "writers", API, "unknown"),
        ("give", "writers", "unknown", "editor"),
        ("take", "writers", API, "reader"),
        ("add", "writers", "nobody@mail.test"),
        ("remove", "unknown", ME),
        ("delete", "unknown"),
    ):
        with pytest.raises(SystemExit):
            world.admin("group", *wrong)
    world.admin("group", "remove", "writers", ME)
    with pytest.raises(SystemExit):
        world.admin("group", "remove", "writers", ME)
    world.admin("group", "take", "writers", API, "editor")
    world.admin("group", "delete", "writers")

    with world.service.sessions() as db:
        lines = db.scalars(select(Event).order_by(Event.id)).all()
    # An invitation says to whom.
    lines = [row for row in lines if row.detail and row.kind != "invited"]
    changes = [(row.kind, row.client_id, row.detail) for row in lines]
    assert changes == [
        ("group-made", None, "writers"),
        ("role-given", API, "writers: editor"),
        ("member-added", None, "writers"),
        ("member-added", None, "writers"),
        ("member-removed", None, "writers"),
        ("role-taken", API, "writers: editor"),
        ("group-removed", None, "writers"),
    ]


def test_a_deleted_account_leaves_its_groups(world: World) -> None:
    join(world, "writers", API, "editor")
    world.admin("delete", ME)
    with world.service.sessions() as db:
        assert db.scalars(select(Group.name)).all() == ["writers"]
        assert db.scalars(select(Membership.account_id)).all() == []
