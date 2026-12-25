# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of the checks: a real PostgreSQL, and a server that plays OSV."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
import redis
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.sillage import (
    Advisory,
    Component,
    Match,
    Product,
    Run,
    Space,
    Version,
    VersionComponent,
)
from vps_run.sillage.check import check_all, check_pending, purge
from vps_run.sillage.osv import Osv

Sessions = sessionmaker[Session]
START = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)
A, B = "pkg:npm/a@1", "pkg:npm/b@1"


class Watch:
    """A space with one product, a clock that the test moves, and OSV."""

    def __init__(self, sessions: Sessions, server: Any) -> None:
        self.sessions = sessions
        self.server = server
        self.now = START
        with sessions.begin() as session:
            space = Space(name="space", secret_hash=b"1", used_at=START)
            session.add(space)
            session.flush()
            product = Product(
                space_id=space.id, name="product", private_prefixes=[], demo=False
            )
            session.add(product)
            session.flush()
            self.product = product.id

    def upload(self, name: str, *purls: str) -> None:
        with self.sessions.begin() as session:
            version = Version(
                product_id=self.product,
                name=name,
                shipped_on=date(2026, 1, 1),
                format="CycloneDX 1.6",
                digest="0" * 64,
                component_count=len(purls),
                skipped=[],
                check_requested_at=self.now,
            )
            session.add(version)
            session.flush()
            for purl in purls:
                component = session.scalar(
                    select(Component).where(Component.purl == purl)
                ) or Component(purl=purl, ecosystem="npm", package="x", version="1")
                session.add(component)
                session.flush()
                session.add(
                    VersionComponent(version_id=version.id, component_id=component.id)
                )

    def clock(self) -> datetime:
        self.now += timedelta(seconds=1)
        return self.now

    def pending(self) -> int:
        with Osv(self.server.url, pause=0, sleep=lambda _: None) as osv:
            return check_pending(self.sessions, osv, self.clock)

    def nightly(self) -> int:
        with Osv(self.server.url, pause=0, sleep=lambda _: None) as osv:
            return check_all(self.sessions, osv, self.clock)

    def version(self, name: str) -> Version:
        with self.sessions() as session:
            return session.scalars(select(Version).where(Version.name == name)).one()

    def news(self, name: str) -> set[str]:
        """The advisories found after the first check of a version."""
        with self.sessions() as session:
            rows = session.scalars(
                select(Match.advisory_id)
                .join(
                    VersionComponent,
                    VersionComponent.component_id == Match.component_id,
                )
                .join(Version, Version.id == VersionComponent.version_id)
                .where(Version.name == name, Match.found_at > Version.first_checked_at)
            )
            return set(rows)

    def matches(self) -> dict[tuple[str, str], bool]:
        """Whether each advisory found is still there."""
        with self.sessions() as session:
            rows = session.execute(
                select(Component.purl, Match.advisory_id, Match.gone_at).join(
                    Match, Match.component_id == Component.id
                )
            )
            return {(purl, advisory): gone is None for purl, advisory, gone in rows}


@pytest.fixture
def watch(database_url: str, osv_server: Any) -> Iterator[Watch]:
    engine = create_engine({"DATABASE_URL": database_url})
    yield Watch(create_sessions(engine), osv_server)
    engine.dispose()


def ghsa(name: str, severity: str = "HIGH", modified: str = "1") -> dict[str, Any]:
    specific = {"severity": severity}
    return {"id": name, "modified": modified, "database_specific": specific}


def test_what_the_first_check_finds_is_not_news(watch: Watch) -> None:
    watch.server.found = {A: ["GHSA-1"]}
    watch.server.records = {"GHSA-1": ghsa("GHSA-1")}
    watch.upload("1.0", A, B)

    assert watch.pending() == 1
    assert watch.version("1.0").first_checked_at is not None
    assert watch.version("1.0").check_requested_at is None
    assert watch.matches() == {(A, "GHSA-1"): True}
    assert watch.news("1.0") == set()
    assert watch.pending() == 0

    # The next night, OSV knows more.
    watch.server.found = {A: ["GHSA-1"], B: ["GHSA-2"]}
    watch.now += timedelta(days=1)
    assert watch.nightly() == 2
    assert watch.news("1.0") == {"GHSA-2"}
    assert watch.nightly() == 0


def test_a_package_of_two_versions_is_asked_once(watch: Watch) -> None:
    watch.upload("1.0", A)
    watch.upload("2.0", A, B)

    assert watch.pending() == 2

    queries = [query for _, body in watch.server.asked for query in body["queries"]]
    assert len(queries) == 2


def test_a_later_version_does_not_make_news(watch: Watch) -> None:
    """The advisory is older than the version: its first check finds it."""
    watch.upload("1.0", A)
    watch.pending()
    watch.server.found = {A: ["GHSA-1"]}
    watch.now += timedelta(hours=1)
    watch.upload("2.0", A)
    watch.pending()

    assert watch.news("1.0") == {"GHSA-1"}
    assert watch.news("2.0") == set()


def test_an_outage_keeps_the_last_answers(watch: Watch) -> None:
    watch.server.found = {A: ["GHSA-1"]}
    watch.upload("1.0", A)
    watch.pending()
    know = watch.server.answer
    watch.server.answer = lambda path, body: (503, {}, b"")
    watch.now += timedelta(days=1)

    watch.nightly()
    watch.upload("2.0", B)
    asked = len(watch.server.asked)
    # OSV is left alone for some minutes.
    assert watch.pending() == 0
    assert len(watch.server.asked) == asked

    assert watch.matches() == {(A, "GHSA-1"): True}
    assert watch.version("2.0").first_checked_at is None
    with watch.sessions() as session:
        errors = session.scalars(select(Run.error).order_by(Run.id)).all()
        assert errors == ["", "OSV did not answer: status 503"]
        checked = select(Component.checked_at).where(Component.purl == A)
        assert (session.scalars(checked).one() or START) < START + timedelta(hours=1)

    watch.server.answer = know
    watch.now += timedelta(minutes=6)
    assert watch.nightly() == 1
    assert watch.pending() == 1


def test_an_advisory_that_is_withdrawn_or_comes_back(watch: Watch) -> None:
    watch.server.found = {A: ["GHSA-1"]}
    watch.upload("1.0", A)
    watch.pending()

    watch.server.found = {}
    watch.now += timedelta(days=1)
    watch.nightly()
    assert watch.matches() == {(A, "GHSA-1"): False}

    watch.server.found = {A: ["GHSA-1"]}
    watch.now += timedelta(days=1)
    watch.nightly()
    assert watch.matches() == {(A, "GHSA-1"): True}
    assert watch.news("1.0") == {"GHSA-1"}


def test_a_change_of_severity_is_dated(watch: Watch) -> None:
    watch.server.found = {A: ["GHSA-1"]}
    watch.server.records = {"GHSA-1": ghsa("GHSA-1", "LOW", "1")}
    watch.upload("1.0", A)
    watch.pending()

    for severity, modified in (("CRITICAL", "2"), ("CRITICAL", "3")):
        watch.server.records = {"GHSA-1": ghsa("GHSA-1", severity, modified)}
        watch.now += timedelta(days=1)
        watch.nightly()

    with watch.sessions() as session:
        advisory = session.scalars(select(Advisory)).one()
    assert (advisory.previous_severity, advisory.severity) == ("low", "critical")
    assert advisory.severity_changed_at
    assert advisory.severity_changed_at.date() == date(2026, 12, 25)
    assert advisory.source == "GitHub Advisory Database"
    # Its text was only read when it changed.
    texts = [path for path, _ in watch.server.asked if "vulns" in path]
    assert len(texts) == 3


def test_a_refused_package_keeps_what_was_found(watch: Watch) -> None:
    watch.server.found = {A: ["GHSA-1"]}
    watch.upload("1.0", A)
    watch.pending()

    watch.server.answer = lambda path, body: (400, {}, b"")
    watch.now += timedelta(days=1)
    watch.nightly()

    assert watch.matches() == {(A, "GHSA-1"): True}
    with watch.sessions() as session:
        assert session.scalars(select(Component.refused)).all() == [True]


def test_what_nobody_uses_is_deleted(watch: Watch) -> None:
    watch.server.found = {A: ["GHSA-1"]}
    watch.upload("1.0", A)
    watch.pending()

    assert purge(watch.sessions, watch.clock) == 0
    assert watch.matches()

    with watch.sessions.begin() as session:
        session.execute(update(Space).values(used_at=START - timedelta(days=366)))
    assert purge(watch.sessions, watch.clock) == 1
    with watch.sessions() as session:
        for model in (Space, Product, Version, Component, Advisory, Match):
            assert session.scalar(select(func.count()).select_from(model)) == 0


def test_the_worker_checks_by_itself(watch: Watch, stack: Any) -> None:
    """The api only writes in the database: the worker finds the version."""
    watch.server.found = {A: ["GHSA-1"]}
    watch.now = datetime.now(UTC)
    watch.upload("1.0", A)
    stack.start_redis()
    stack.wait_for_redis(redis.Redis(port=stack.port))
    engine = watch.sessions.kw["bind"]
    worker = stack.start_worker(
        {
            "REDIS_URL": f"redis://127.0.0.1:{stack.port}/0",
            "DATABASE_URL": engine.url.set(drivername="postgresql").render_as_string(),
            "OSV_ENABLED": "true",
            "OSV_URL": watch.server.url,
        }
    )

    assert stack.eventually(lambda: bool(watch.matches())), worker.read()
    assert stack.eventually(lambda: watch.version("1.0").first_checked_at is not None)
