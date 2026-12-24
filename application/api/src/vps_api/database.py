# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The sessions of the routes on the database."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session, sessionmaker


def open_session(request: Request) -> Iterator[Session]:
    """A session for the request, that connects when it is first used.

    It does not commit: the answer is sent before this function ends, so a route that
    writes commits itself.
    """
    sessions: sessionmaker[Session] = request.app.state.sessions
    with sessions() as session:
        yield session


DatabaseSession = Annotated[Session, Depends(open_session)]
