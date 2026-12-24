# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The sessions of the routes on the database."""

import logging
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

logger = logging.getLogger("uvicorn.error")


def open_session(request: Request) -> Iterator[Session]:
    """A session for the request, that connects when it is first used.

    It does not commit: the answer is sent before this function ends, so a route that
    writes commits itself.
    """
    sessions: sessionmaker[Session] = request.app.state.sessions
    session = sessions()
    try:
        yield session
    finally:
        try:
            session.close()
        except SQLAlchemyError as error:
            # Raising would cut the answer, and what matters was committed before it.
            logger.warning("the database left during a request: %s", error)
            session.invalidate()


DatabaseSession = Annotated[Session, Depends(open_session)]
