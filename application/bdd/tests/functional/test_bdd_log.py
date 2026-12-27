# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: the log of the register, on a real PostgreSQL."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import insert, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.log import complete, log_size, reader
from vps_bdd.merkle import fold, leaf_hash, node_hash, root
from vps_bdd.models.greffier import Entry, Head, Node


@pytest.fixture
def sessions(database_url: str) -> sessionmaker[Session]:
    return create_sessions(create_engine({"DATABASE_URL": database_url}))


def add(session: Session, count: int) -> None:
    size = log_size(session)
    now = datetime.now(UTC)
    rows = [
        {
            "position": position,
            "body": str(position),
            "hash": leaf_hash(str(position).encode()),
            "event": "round",
            "at": now,
        }
        for position in range(size, size + count)
    ]
    session.execute(insert(Entry), rows)
    complete(session, size, size + count)


def test_the_root_is_the_same_however_the_entries_came(
    sessions: sessionmaker[Session],
) -> None:
    with sessions.begin() as session:
        assert log_size(session) == 0
        for count in (1, 254, 1, 1, 600, 66000):
            add(session, count)

    with sessions() as session:
        size = log_size(session)
        assert size == 66857
        hashes = [leaf_hash(str(i).encode()) for i in range(size)]
        full = [fold(hashes[i * 256 : i * 256 + 256]) for i in range(size // 256)]
        nodes = select(Node.level, Node.hash).order_by(Node.level, Node.position)
        assert [tuple(row) for row in session.execute(nodes)] == [
            *((1, hash_) for hash_ in full),
            (2, fold(full[:256])),
        ]
        # 66857 = 65536 + 1024 + 256 + 41: the last ones are not full subtrees of 256.
        last = root(lambda _, start, end: hashes[start:end], 66816, size)
        rest = node_hash(fold(full[256:260]), node_hash(full[260], last))
        assert root(reader(session), 0, size) == node_hash(fold(full[:256]), rest)


def test_hashes_that_are_not_there_are_an_error(
    sessions: sessionmaker[Session],
) -> None:
    with sessions() as session, pytest.raises(ValueError, match="no hashes"):
        reader(session)(0, 0, 1)


@pytest.mark.parametrize("table", ["greffier_entry", "greffier_node", "greffier_head"])
@pytest.mark.parametrize(
    "statement", ["UPDATE {} SET hash = ''", "DELETE FROM {}", "TRUNCATE {}"]
)
def test_the_database_refuses_to_change_the_log(
    sessions: sessionmaker[Session], table: str, statement: str
) -> None:
    if table == "greffier_head":
        statement = statement.replace("hash", "note")
    with sessions.begin() as session:
        add(session, 256)
        session.add(
            Head(size=256, at=datetime.now(UTC), note="", key="", temporary=True)
        )

    with (
        pytest.raises(DBAPIError, match="never changed nor deleted"),
        sessions.begin() as session,
    ):
        session.execute(text(statement.format(table)))
