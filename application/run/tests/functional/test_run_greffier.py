# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: rounds written in a real PostgreSQL, alone and by a real worker."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.log import log_size, reader
from vps_bdd.merkle import leaf_hash, root
from vps_bdd.models.greffier import Action, Entry, Head, Tag
from vps_run.greffier.git import Reading
from vps_run.greffier.note import SigningKey, temporary_key
from vps_run.greffier.register import Refused, write_round

A, B, C = "a" * 40, "b" * 40, "c" * 40
START = datetime(2026, 1, 1, tzinfo=UTC)


class Register:
    """Writes one round an hour, from January 1st."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self.sessions = sessions
        self.key = SigningKey.generate("test/log")

    def write(self, hour: int, **actions: dict[str, str] | str) -> list[dict[str, Any]]:
        """The entries of a round that read these tags, or failed for this reason."""
        at = START + timedelta(hours=hour)
        readings = [
            Reading(f"o/{name}", at, {}, read)
            if isinstance(read, str)
            else Reading(f"o/{name}", at, read)
            for name, read in actions.items()
        ]
        with self.sessions.begin() as session:
            before = log_size(session)
            write_round(session, readings, at, at, self.key)
        with self.sessions() as session:
            query = select(Entry.body).where(Entry.position >= before)
            bodies = session.scalars(query.order_by(Entry.position))
            return [json.loads(body) for body in bodies]


@pytest.fixture
def register(database_url: str) -> Register:
    return Register(create_sessions(create_engine({"DATABASE_URL": database_url})))


def events(entries: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    names = ("event", "tag", "before", "after")
    return [tuple(entry[name] for name in names) for entry in entries if "tag" in entry]


def test_each_change_of_a_tag_is_an_entry(register: Register) -> None:
    first = register.write(0, a={"v1": A, "v1.0.0": A})
    assert [entry["event"] for entry in first] == ["follow", "first", "first", "round"]
    assert first[1]["previous_read"] is None

    assert events(register.write(1, a={"v1": A, "v1.0.0": A})) == []
    entries = register.write(2, a={"v1": B, "v1.0.0": A, "v1.0.1": B})
    assert events(entries) == [("moved", "v1", A, B), ("new", "v1.0.1", None, B)]
    assert entries[0]["at"] == "2026-01-01T02:00:00Z"
    assert entries[0]["previous_read"] == "2026-01-01T01:00:00Z"
    entries = register.write(3, a={"v1": B, "v1.0.1": B})
    assert events(entries) == [("deleted", "v1.0.0", A, None)]
    entries = register.write(4, a={"v1": B, "v1.0.0": C, "v1.0.1": B})
    assert events(entries) == [("returned", "v1.0.0", None, C)]

    with register.sessions() as session:
        tags = {tag.name: tag for tag in session.scalars(select(Tag))}
        state = {name: (t.commit, t.kind, t.movements) for name, t in tags.items()}
    assert state == {
        "v1": (B, "floating", 1),
        "v1.0.0": (C, "exact", 2),
        "v1.0.1": (B, "exact", 0),
    }


def test_a_failure_is_not_a_deletion(register: Register) -> None:
    register.write(0, a={"v1": A}, b={"v1": A})
    entries = register.write(1, a="http 404", b={"v1": A})
    assert events(entries) == []
    assert (entries[-1]["read"], entries[-1]["failed"]) == (1, ["o/a"])

    entries = register.write(2, a={"v1": B}, b={"v1": A})
    assert entries[0]["previous_read"] == "2026-01-01T00:00:00Z"
    assert entries[-1]["failed"] == []
    with register.sessions() as session:
        assert session.scalar(select(Action.failure).where(Action.name == "o/a")) == ""


def test_the_round_holds_the_hash_of_all_the_tags(register: Register) -> None:
    last = register.write(0, b={"v2": B, "v1": A}, a={"v1": C})[-1]

    lines = f"o/a v1 {C}\no/b v1 {A}\no/b v2 {B}\n"
    assert last["state"] == sha256(lines.encode()).hexdigest()
    assert last["tags"] == 3
    register.write(1, b={"v2": B, "v1": A}, a="timeout")
    again = register.write(2, b={"v1": A, "v2": B}, a={"v1": C})[-1]
    assert again["state"] == last["state"]


def test_the_list_may_change(register: Register) -> None:
    register.write(0, a={"v1": A}, b={"v1": A})
    entries = register.write(1, b={"v1": A})
    assert [(e["event"], e.get("action")) for e in entries] == [
        ("unfollow", "o/a"),
        ("round", None),
    ]
    assert entries[-1]["tags"] == 1

    entries = register.write(2, a={"v1": B}, b={"v1": A})
    assert [entry["event"] for entry in entries] == ["follow", "moved", "round"]
    assert entries[1]["previous_read"] == "2026-01-01T00:00:00Z"


def test_a_version_of_two_numbers_floats_once_a_longer_one_comes(
    register: Register,
) -> None:
    def kind() -> str | None:
        with register.sessions() as session:
            return session.scalar(select(Tag.kind).where(Tag.name == "v1.2"))

    register.write(0, a={"v1.2": A})
    assert kind() == "exact"
    register.write(1, a={"v1.2": A, "v1.2.1": A})
    assert kind() == "floating"


def test_every_round_has_a_signed_head_of_the_whole_log(register: Register) -> None:
    tags = {f"v1.0.{number}": A for number in range(700)}
    register.write(0, a=tags)
    register.write(1, a={**tags, "v1": A})

    with register.sessions() as session:
        entries = session.scalars(select(Entry).order_by(Entry.position)).all()
        heads = session.scalars(select(Head).order_by(Head.size)).all()
        assert [head.size for head in heads] == [702, 704]
        for head in heads:
            root_ = root(reader(session), 0, head.size)
            assert head.note == register.key.checkpoint(head.size, root_)
            assert head.key == register.key.verifier
            assert not head.temporary
    assert [leaf_hash(entry.body.encode()) for entry in entries] == [
        entry.hash for entry in entries
    ]


def test_another_key_cannot_follow_the_one_of_the_log(register: Register) -> None:
    register.write(0, a={"v1": A})
    register.key = SigningKey.generate("test/log")

    for key in (register.key, temporary_key()):
        register.key = key
        with pytest.raises(Refused, match="another key"):
            register.write(1, a={"v1": A})


def test_a_late_round_is_not_written(register: Register) -> None:
    register.write(1, a={"v1": A})
    register.write(2, a={"v1": A})

    with pytest.raises(Refused, match="another round"):
        register.write(-1, a={"v1": B})


# The worker of the test, which reads no tag on github.com.
TASKS = """
from datetime import UTC, datetime

from vps_run.greffier import tasks
from vps_run.greffier.git import Reading


def read_all(actions):
    now = datetime.now(UTC).replace(microsecond=0)
    return [Reading(action, now, {"v1": "a" * 40}) for action in actions]


tasks.read_all = read_all
"""


def test_the_worker_writes_a_round_by_itself(stack: Any, database_url: str) -> None:
    tasks = stack.make("tasks") / "test_reader.py"
    tasks.write_text(TASKS)
    stack.start_redis()
    worker = stack.start_worker(
        {
            "REDIS_URL": f"redis://127.0.0.1:{stack.port}/0",
            "DATABASE_URL": database_url,
            "GREFFIER_ENABLED": "true",
        },
        tasks,
    )
    sessions = create_sessions(create_engine({"DATABASE_URL": database_url}))

    def heads() -> list[Head]:
        with sessions() as session:
            return list(session.scalars(select(Head)))

    assert stack.eventually(lambda: bool(heads()), 60), worker.read()
    assert stack.eventually(lambda: "a temporary key signs" in worker.read())
    assert [head.temporary for head in heads()] == [True]
    with sessions() as session:
        read = select(Action).where(Action.last_read_at.is_not(None))
        assert len(session.scalars(read).all()) > 200


def test_the_demonstration_never_mixes_with_a_real_register(
    database_url: str,
) -> None:
    command = [sys.executable, "-m", "vps_run.greffier.demonstration"]
    environment = {**os.environ, "DATABASE_URL": database_url}

    subprocess.run(command, env=environment, check=True)
    again = subprocess.run(command, env=environment, capture_output=True, check=False)

    assert b"not empty" in again.stderr
    register = Register(create_sessions(create_engine({"DATABASE_URL": database_url})))
    with register.sessions() as session:
        head = session.scalars(select(Head).order_by(Head.size.desc())).first()
        assert head and head.note.startswith("greffier.invalid/demonstration\n")
        events = session.scalars(select(Entry.event).distinct()).all()
    assert {"first", "new", "moved", "deleted", "round"} <= set(events)
    with pytest.raises(Refused, match="another key"):
        register.write(24 * 3650, a={"v1": A})
