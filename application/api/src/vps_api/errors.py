# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The answers when something is wrong: never what was sent, never an unexplained 500."""

import logging
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

logger = logging.getLogger("uvicorn.error")

# Enough to correct a form.
MAX_PROBLEMS = 20


async def unavailable(request: Request, error: Exception) -> Response:
    """The database is away, or too busy: the client may try again."""
    logger.warning("the database does not answer: %s", type(error).__name__)
    detail = {"code": "unavailable", "message": "the database does not answer"}
    return JSONResponse(
        {"detail": detail}, status_code=503, headers={"Retry-After": "10"}
    )


def _part(part: Any) -> Any:
    """A name that the client chose may be anything, and not even be text."""
    if isinstance(part, str):
        return part[:40].encode("ascii", "replace").decode()
    return part


async def invalid(request: Request, error: Exception) -> Response:
    """Says what is wrong and where, without repeating what was sent."""
    errors = error.errors() if isinstance(error, RequestValidationError) else []
    problems = [
        {
            "loc": [_part(part) for part in one["loc"]],
            "msg": one["msg"],
            "type": one["type"],
        }
        for one in errors[:MAX_PROBLEMS]
    ]
    return JSONResponse({"detail": problems}, status_code=422)


def install(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, invalid)
    for kind in (OperationalError, PoolTimeoutError):
        app.add_exception_handler(kind, unavailable)
