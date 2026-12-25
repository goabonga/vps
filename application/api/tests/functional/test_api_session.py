# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: the session of a request, and a PostgreSQL that ends its connection."""

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from vps_api.database import open_session
from vps_bdd.engine import create_engine, create_sessions


@pytest.fixture
def sessions(database_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine({"DATABASE_URL": database_url})
    yield create_sessions(engine)
    engine.dispose()


def test_a_connection_lost_after_the_answer_is_not_an_error(
    sessions: sessionmaker[Session],
) -> None:
    """The answer is already on its way: an error would cut it."""
    state = SimpleNamespace(sessions=sessions)
    request: Any = SimpleNamespace(app=SimpleNamespace(state=state))
    opened = open_session(request)
    pid = next(opened).scalar(text("SELECT pg_backend_pid()"))
    with sessions.begin() as other:
        other.execute(text("SELECT pg_terminate_backend(:pid, 5000)"), {"pid": pid})

    assert next(opened, None) is None

    again = open_session(request)
    assert next(again).scalar(text("SELECT 1")) == 1
    assert next(again, None) is None
