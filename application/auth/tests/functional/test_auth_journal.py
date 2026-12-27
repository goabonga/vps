# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The audit log: who did what."""

import json
from dataclasses import replace
from uuid import uuid4

from auth_world import ME, World
from sqlalchemy import select

from vps_auth.background import clean
from vps_auth.keyring import Keyring
from vps_auth.models import Event
from vps_auth.service import Actor


def lines(world: World, *kinds: str) -> list[Event]:
    with world.service.sessions() as db:
        found = select(Event).where(Event.kind.in_(kinds)).order_by(Event.id)
        return list(db.scalars(found))


def test_a_command_is_told_from_what_people_do(world: World) -> None:
    browser = world.signed_in()
    browser.submit("/account/sessions", "/account", session="others")
    world.admin("sign-out", ME)
    world.admin("disable", ME)
    ended = lines(world, "sessions-ended")
    assert [row.source for row in ended] == [None, "command", "command"]
    assert {row.account_id for row in ended} == {world.account().id}
    # A command has no account: nobody else is accused.
    assert {row.actor_id for row in ended} == {None}
    own = lines(world, "sign-in", "account-opened")
    assert [row.source for row in own] == [None, None]


def test_somebody_reads_that_a_command_acted_on_them(world: World) -> None:
    world.admin("sign-out", ME)
    events = json.loads(world.admin("export", ME))["events"]
    found = {event["kind"]: event["source"] for event in events}
    assert found["sessions-ended"] == "command"
    assert found["account-opened"] is None


def test_nobody_learns_the_address_of_an_administrator(world: World) -> None:
    world.signed_in()
    actor = Actor("console", uuid4(), "198.51.100.7")
    with world.service.sessions.begin() as db:
        there = replace(world.service, actor=actor)
        there.record(db, "account-enabled", world.account().id)
    given = world.admin("export", ME)
    assert "account-enabled" in given
    assert "198.51.100.7" not in given
    # Their own one is there.
    assert "192.0.2.1" in given


def test_what_administrators_did_is_kept_for_a_year(world: World) -> None:
    service = replace(world.service, actor=Actor("console", uuid4(), "192.0.2.7"))
    with service.sessions.begin() as db:
        service.record(db, "group-made", detail="readers")
        service.record(db, "invited", detail="n***@mail.test")
    world.browser().submit("/sign-in", email=ME, password="not this one")
    query = select(Event.kind, Event.address, Event.detail).order_by(Event.id)

    def kept(days: int) -> list[tuple[str | None, ...]]:
        world.clock.advance(days=days)
        clean(world.service, Keyring(world.service))
        with world.service.sessions() as db:
            found = db.execute(query.where(Event.source == "console")).all()
            others = db.scalars(select(Event.id).where(Event.source.is_(None)))
            assert bool(others.all()) == (days == 0)
        return [tuple(row) for row in found]

    assert kept(0) == [
        ("group-made", "192.0.2.7", "readers"),
        ("invited", "192.0.2.7", "n***@mail.test"),
    ]
    # Who and what stays. Where from, and whom, does not.
    gone = [("group-made", None, "readers"), ("invited", None, None)]
    assert kept(91) == gone
    assert kept(273) == gone
    assert kept(2) == []
