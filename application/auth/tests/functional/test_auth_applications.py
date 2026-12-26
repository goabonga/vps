# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The applications of the database, beside the ones of the settings."""

import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any

import pytest
from auth_world import (
    API,
    APP,
    SECRETS,
    VERIFIER,
    Clock,
    World,
    authorize,
    clients,
    returned,
)
from sqlalchemy import delete, update
from sqlalchemy.exc import OperationalError

from vps_auth.applications import EVERY, OLDEST, Applications, Reader, refresh
from vps_auth.models import Application, ApplicationSecret
from vps_auth.protocol.clients import digest
from vps_auth.service import EVENTS

SECRET, NEXT = "first-" + "s" * 40, "next-" + "s" * 40
ADDED = {
    "name": "Links",
    "redirect_uris": [f"{APP}/back"],
    "audiences": [API],
    "first_party": True,
}


@pytest.fixture
def known(
    make_world: Callable[..., World], monkeypatch: pytest.MonkeyPatch
) -> tuple[World, Applications, Clock]:
    """A world whose applications are read from the database too."""
    monkeypatch.setitem(SECRETS, "links", SECRET)
    clock = Clock()
    found = Applications(clients(), clock)
    world = make_world(clients=found)
    world.open_account()
    return world, found, clock


def add(world: World, name: str = "links", **changed: Any) -> None:
    now = world.service.now()
    with world.service.sessions.begin() as db:
        values = {"version": 1, "created_at": now, "changed_at": now}
        db.add(Application(id=name, declaration={**ADDED, **changed}, **values))
        db.flush()
        db.add(
            ApplicationSecret(
                application_id=name, digest=digest(SECRET), created_at=now
            )
        )


def ask(world: World, secret: str, name: str = "links") -> int:
    """Whether the application is known with this secret: 400 when it is, else 401."""
    SECRETS[name] = secret
    values = {"grant_type": "authorization_code", "code": "none"}
    code: int = world.call("/token", name, **values).status_code
    return code


def exchange(world: World, code: str) -> Any:
    values = {"grant_type": "authorization_code", "code": code}
    back = {"redirect_uri": f"{APP}/back", "code_verifier": VERIFIER}
    return world.call("/token", "links", **values, **back)


def test_an_added_application_signs_people_in(
    known: tuple[World, Applications, Clock],
) -> None:
    world, _, _ = known
    add(world)
    browser = world.signed_in()
    asked = authorize("app").replace("client_id=app", "client_id=links")
    assert browser.get(asked).status_code == 400
    # Both ports see it, once either of them has read it.
    refresh(world.service)
    code = returned(browser.get(asked))["code"]
    answer = exchange(world, code)
    assert answer.status_code == 200, answer.text
    token = answer.json()["access_token"]
    assert world.is_active(token)

    with world.service.sessions.begin() as db:
        db.execute(update(Application).values(disabled_at=world.service.now()))
    refresh(world.service)
    assert not world.is_active(token)
    assert browser.get(asked).status_code == 400
    assert ask(world, SECRET) == 401


def test_two_secrets_work_until_the_first_one_ends(
    known: tuple[World, Applications, Clock],
) -> None:
    world, _, _ = known
    add(world)
    now = world.service.now()
    with world.service.sessions.begin() as db:
        db.execute(update(ApplicationSecret).values(ends_at=now + timedelta(hours=1)))
        db.add(
            ApplicationSecret(
                application_id="links", digest=digest(NEXT), created_at=now
            )
        )
    refresh(world.service)
    assert [ask(world, one) for one in (SECRET, NEXT, "other")] == [400, 400, 401]
    world.clock.advance(hours=1)
    refresh(world.service)
    assert [ask(world, one) for one in (SECRET, NEXT)] == [401, 400]


def test_an_application_without_a_secret_is_never_proved(
    known: tuple[World, Applications, Clock],
) -> None:
    world, found, _ = known
    add(world)
    with world.service.sessions.begin() as db:
        db.execute(delete(ApplicationSecret))
    refresh(world.service)
    assert "links" in found
    assert [ask(world, one) for one in (SECRET, "x")] == [401, 401]


def test_the_settings_win(known: tuple[World, Applications, Clock]) -> None:
    world, found, _ = known
    before = EVENTS.labels("application-ignored")._value.get()
    add(world, "app")
    add(world, "links")
    for _ in range(3):
        refresh(world.service)
    assert found["app"] == clients()["app"]
    assert "links" in found
    # Told once, not every 2 seconds.
    assert EVENTS.labels("application-ignored")._value.get() == before + 1


def test_one_that_is_wrong_does_not_stop_the_others(
    known: tuple[World, Applications, Clock],
) -> None:
    world, found, _ = known
    add(world, "links")
    add(world, "wrong", redirect_uris=["http://app.test/back"])
    refresh(world.service)
    assert "links" in found
    assert "wrong" not in found


def test_what_was_read_too_long_ago_is_not_trusted(
    known: tuple[World, Applications, Clock],
) -> None:
    """Without the database, nobody knows whether an application was disabled."""
    world, found, clock = known
    add(world)
    refresh(world.service)
    clock.advance(seconds=OLDEST)
    assert "links" in found
    clock.advance(seconds=1)
    assert "links" not in found
    assert "app" in found
    refresh(world.service)
    assert "links" in found


def test_who_reads_never_waits(known: tuple[World, Applications, Clock]) -> None:
    """The gate looks for the application of each request, for all of them at once."""
    world, found, _ = known
    add(world)
    refresh(world.service)
    waiting, go = threading.Event(), threading.Event()

    @contextmanager
    def slow() -> Iterator[Any]:
        waiting.set()
        go.wait(10)
        with sessions() as db:
            yield db

    sessions = world.service.sessions
    object.__setattr__(world.service, "sessions", slow)
    reading = threading.Thread(target=refresh, args=(world.service,))
    reading.start()
    try:
        assert waiting.wait(10)
        assert found["links"].name == "Links"
        assert {"app", "links"} <= set(found)
    finally:
        go.set()
        reading.join()


def test_a_database_that_fails_does_not_stop_the_reader(
    known: tuple[World, Applications, Clock],
    caplog: pytest.LogCaptureFixture,
) -> None:
    world, found, _ = known
    add(world)
    reader = Reader(world.service)
    sessions = world.service.sessions

    def fail() -> Any:
        raise OperationalError("", {}, Exception())

    object.__setattr__(world.service, "sessions", fail)
    reader.turn()
    reader.turn()
    assert caplog.text.count("applications-not-read") == 1
    object.__setattr__(world.service, "sessions", sessions)
    reader.turn()
    assert "links" in found


def test_another_process_sees_a_change_within_seconds(
    known: tuple[World, Applications, Clock],
) -> None:
    """The reader of each process, and nothing that tells it."""
    world, found, _ = known
    reader = Reader(world.service)
    reader.start()
    try:
        add(world)
        deadline = time.monotonic() + 10
        while "links" not in found and time.monotonic() < deadline:
            time.sleep(0.05)
        assert "links" in found
        assert EVERY <= 2
    finally:
        reader.stop()
    assert not reader.is_alive()
