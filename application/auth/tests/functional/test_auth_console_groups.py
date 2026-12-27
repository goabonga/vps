# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""An administrator makes groups, chooses what they give, and who is in them."""

import re
from collections.abc import Callable
from typing import Any

import pytest
from auth_console import BOSS, Desk, open_console
from auth_world import API, ME, World
from sqlalchemy import select

from vps_auth.models import Application, Event, Group, GroupRole


@pytest.fixture
def desk(make_world: Callable[..., World]) -> Desk:
    made = open_console(make_world)
    made.world.open_account()
    made.enter()
    return made


def do(desk: Desk, act: str, group: str = "editors", /, **values: str) -> Any:
    """A form of the page of a group, and the answer to what it breaks."""
    answer = desk.send(f"/groups/{group}/{act}", f"/groups/{group}", **values)
    if answer.status_code == 200 and "This is what happens" in answer.text:
        fields = re.findall(
            r'type="hidden" name="([\w.:-]+)" value="([^"]*)"', answer.text
        )
        return desk.post(f"/groups/{group}/{act}", **dict(fields))
    return answer


def roles(desk: Desk) -> list[str]:
    token = desk.world.tokens(desk.world.signed_in())["access_token"]
    found = desk.world.call("/introspect", API, token=token).json()["roles"]
    return list(found)


def test_a_group_gives_a_role_to_its_members(desk: Desk) -> None:
    answer = desk.send("/groups", "/groups", name="editors")
    assert answer.headers["location"] == "/groups/editors"
    assert do(desk, "give", role=f"{API}:editor").status_code == 303
    assert do(desk, "add", email=ME.upper()).status_code == 303
    assert roles(desk) == ["editor"]
    page = desk.get("/groups/editors")
    assert ME in page
    assert "1 member" in desk.get("/groups")

    # Every administrator reads who got what.
    said = " ".join(text for to, _, text in desk.world.mailbox.messages if to == BOSS)
    assert f"The group editors now gives the role editor in {API}." in said
    assert f"{ME} was added to the group editors." in said

    assert do(desk, "rename", name="writers").headers["location"] == "/groups/writers"
    assert desk.console.get("/groups/editors").status_code == 404
    assert roles(desk) == ["editor"]

    assert do(desk, "leave", "writers", email=ME).status_code == 303
    assert roles(desk) == []
    do(desk, "take", "writers", role=f"{API}:editor")
    do(desk, "remove", "writers")
    said = " ".join(
        " ".join(text.split())
        for to, _, text in desk.world.mailbox.messages
        if to == BOSS
    )
    for told in (
        "The group editors was created.",
        "The group editors is now called writers.",
        f"{ME} was taken out of the group writers.",
        f"The group writers does not give the role editor in {API} any more.",
        "The group writers was removed.",
    ):
        assert told in said


def test_what_is_lost_is_said_before(desk: Desk) -> None:
    for name in ("editors", "others"):
        desk.world.admin("group", "create", name)
        desk.world.admin("group", "give", name, API, "reader")
        desk.world.admin("group", "add", name, ME)
    desk.world.admin("group", "give", "editors", API, "editor")
    out = desk.send("/groups/editors/leave", "/groups/editors", email=ME)
    # Another group gives the role of a reader.
    assert f"They lose these roles at once: editor in {API}." in out.text
    taken = desk.send("/groups/editors/take", "/groups/editors", role=f"{API}:editor")
    assert f"1 people lose the role editor in {API}" in taken.text
    gone = desk.send("/groups/editors/remove", "/groups/editors")
    assert f"editor in {API}, reader in {API}" in gone.text
    # Nothing was changed, nor written, until it is accepted.
    assert roles(desk) == ["editor", "reader"]
    query = select(Event.kind).where(Event.source == "console")
    with desk.world.service.sessions() as db:
        kinds = set(db.scalars(query))
    assert not kinds & {"member-removed", "role-taken", "group-removed"}

    assert do(desk, "take", role=f"{API}:editor").status_code == 303
    assert roles(desk) == ["reader"]
    assert do(desk, "remove").status_code == 303
    assert do(desk, "remove", "others").status_code == 303
    assert roles(desk) == []
    assert "None yet" in desk.get("/groups")


def test_who_did_it_is_in_the_log(desk: Desk) -> None:
    desk.send("/groups", "/groups", name="editors")
    do(desk, "rename", name="writers")
    do(desk, "add", "writers", email=ME)
    boss = desk.world.account(BOSS).id
    query = select(Event).where(Event.source == "console").order_by(Event.id)
    with desk.world.service.sessions() as db:
        found = db.scalars(query).all()
    assert [one.kind for one in found] == [
        "group-made",
        "group-renamed",
        "member-added",
    ]
    assert {(one.actor_id, one.address) for one in found} == {(boss, "192.0.2.7")}
    assert found[1].changes == {"name": ["editors", "writers"]}
    assert found[2].account_id == desk.world.account().id


def test_what_is_refused(desk: Desk) -> None:
    desk.world.admin("group", "create", "editors")
    desk.world.admin("group", "give", "editors", API, "reader")
    desk.world.admin("group", "add", "editors", ME)
    for name in ("editors", "Editors", "a b", "", "a" * 64, "../log"):
        assert desk.send("/groups", "/groups", name=name).status_code == 409
        assert do(desk, "rename", name=name).status_code == 409
    for role in (f"{API}:owner", "nothing:reader", "", "app:"):
        assert do(desk, "give", role=role).status_code == 409
        assert do(desk, "take", role=role).status_code == 409
    for email in ("nobody@mail.test", "", "<b>"):
        assert do(desk, "add", email=email).status_code == 409
        assert do(desk, "leave", email=email).status_code == 409
    for name in ("nothing", "%00", "A"):
        assert desk.console.get(f"/groups/{name}").status_code == 404
    csrf = re.search(r'name="csrf" value="(\w+)"', desk.get("/"))
    assert csrf
    for act in ("rename", "remove", "give", "take", "add", "leave"):
        answer = desk.post(f"/groups/%00/{act}", csrf=csrf[1], name="b", email=ME)
        assert answer.status_code == 409


def test_a_role_that_was_removed_is_not_given(desk: Desk) -> None:
    """The process may not have read yet that the application changed."""
    form = {
        "kind": "service",
        "id": "store",
        "name": "Store",
        "roles": "keeper",
    }
    desk.send("/applications", "/new-application?kind=service", **form)
    desk.world.admin("group", "create", "editors")
    service = desk.world.service
    assert service.settings.clients["store"].roles == {"keeper"}
    with service.sessions.begin() as db:
        db.get_one(Application, "store").declaration = {"name": "Store"}
    assert do(desk, "give", role="store:keeper").status_code == 409
    with service.sessions() as db:
        assert not db.scalars(select(GroupRole)).all()
        assert db.scalars(select(Group.name)).all() == ["editors"]
