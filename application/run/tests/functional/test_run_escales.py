# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: what the daily tasks write in a real PostgreSQL."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.escales import EscalesFeed, EscalesStack
from vps_escales.rules import Application, catalogue
from vps_escales.versions import Version
from vps_run import escales, releases


@pytest.fixture
def sessions(
    database_url: str, monkeypatch: pytest.MonkeyPatch
) -> Iterator[sessionmaker[Session]]:
    engine = create_engine({"DATABASE_URL": database_url})
    sessions = create_sessions(engine)
    monkeypatch.setattr(escales, "sessions", sessions)
    monkeypatch.setattr(escales, "PAUSE", 0)
    yield sessions
    engine.dispose()


class Projects:
    """The projects, that release what the test wants."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.released: dict[str, list[str] | None] = {}
        self.etags: list[str | None] = []
        monkeypatch.setattr(releases, "look", self.look)

    def look(
        self, application: Application, etag: str | None
    ) -> tuple[list[Version] | None, str | None]:
        self.etags.append(etag)
        if application.id not in self.released:
            raise releases.FeedError("away")
        found = self.released[application.id]
        if found is None:
            return None, "etag"
        return list(map(Version.parse, found)), "etag"


@pytest.fixture
def projects(monkeypatch: pytest.MonkeyPatch) -> Projects:
    return Projects(monkeypatch)


def latest(sessions: sessionmaker[Session], application: str) -> list[str]:
    with sessions() as session:
        feed = session.get(EscalesFeed, application)
        assert feed
        return feed.latest


def tomorrow(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as session:
        past = datetime.now(UTC) - timedelta(days=1)
        session.execute(update(EscalesFeed).values(checked_at=past))


def test_the_new_releases_are_kept(
    sessions: sessionmaker[Session],
    projects: Projects,
    caplog: pytest.LogCaptureFixture,
) -> None:
    projects.released = {"nextcloud": ["35.0.6", "35.0.5", "36.0.0"]}

    report = escales.look_for_releases()

    assert report["nextcloud"] == "read"
    assert latest(sessions, "nextcloud")[-3:] == ["34.0.7", "35.0.6", "36.0.0"]
    assert "Nextcloud: nobody read the notes of 36" in caplog.text


def test_a_source_that_fails_does_not_stop_the_others(
    sessions: sessionmaker[Session],
    projects: Projects,
    caplog: pytest.LogCaptureFixture,
) -> None:
    projects.released = {"postgresql": ["18.8"]}

    report = escales.look_for_releases()

    fed = {app.id for app in catalogue().values() if app.feed}
    assert report.keys() == fed
    assert {name for name, result in report.items() if result != "failed"} == {
        "postgresql"
    }
    assert "releases of immich: away" in caplog.text


def test_nothing_is_asked_twice_on_the_same_day(
    sessions: sessionmaker[Session], projects: Projects
) -> None:
    projects.released = {"nextcloud": ["35.0.6"]}
    escales.look_for_releases()

    assert escales.look_for_releases()["nextcloud"] == "recent"


def test_what_is_known_stays_when_nothing_changed(
    sessions: sessionmaker[Session], projects: Projects
) -> None:
    projects.released = {"nextcloud": ["35.0.6"]}
    escales.look_for_releases()
    tomorrow(sessions)
    projects.released = {"nextcloud": None}

    assert escales.look_for_releases()["nextcloud"] == "same"
    assert "etag" in projects.etags
    assert latest(sessions, "nextcloud")[-1] == "35.0.6"


def test_an_old_rule_is_told(
    sessions: sessionmaker[Session],
    projects: Projects,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    projects.released = {"nextcloud": ["35.0.6"]}
    monkeypatch.setattr(escales, "is_old", lambda *_: True)

    escales.look_for_releases()

    assert "Nextcloud: 11 rules are old" in caplog.text


def test_only_the_stacks_that_nobody_opens_are_deleted(
    sessions: sessionmaker[Session],
) -> None:
    now = datetime.now(UTC)
    with sessions.begin() as session:
        for number, days in enumerate((0, 179, 181, 400)):
            stack = EscalesStack(
                secret_hash=bytes([number]) * 32,
                services=[],
                done=[],
                used_at=now - timedelta(days=days),
            )
            session.add(stack)

    assert escales.forget_stacks() == 2
    assert escales.forget_stacks() == 0
    with sessions() as session:
        left = session.scalars(select(EscalesStack.secret_hash)).all()
    assert {key[0] for key in left} == {0, 1}
