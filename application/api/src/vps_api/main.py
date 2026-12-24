# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""HTTP API of the application. Every route lives under /api."""

import logging
import os
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.orm import Session, sessionmaker

from vps_api import __version__
from vps_api.building_log import (
    buildings,
    entries,
    example,
    expenses,
    handover,
    links,
    shares,
)
from vps_api.building_log.limits import BodyLimit, Limiter
from vps_api.database import DatabaseSession
from vps_bdd.engine import create_engine, create_sessions

logger = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api")


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness probe: a restart would not bring the database back, so it is not asked."""
    return {"status": "ok"}


@router.get("/ready", responses={503: {"description": "The database does not answer"}})
def ready(session: DatabaseSession) -> dict[str, str]:
    """Readiness probe: says whether the database answers."""
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        logger.warning("the database does not answer: %s", error)
        raise HTTPException(503, "the database does not answer") from error
    return {"status": "ok"}


@router.get("/version")
def version() -> dict[str, str]:
    """Name and version of the running API."""
    return {"name": "vps-api", "version": __version__}


def log_router() -> APIRouter:
    """The log of a building, a module for each subject."""
    log = APIRouter(prefix="/api/building-log", tags=["building log"])
    for module in (buildings, links, shares, entries, expenses, handover, example):
        log.include_router(module.router)
    return log


async def not_stored(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """The answers belong to who asked: no cache keeps them."""
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


async def unavailable(request: Request, error: Exception) -> Response:
    """The database is away, or too busy: the client may try again."""
    logger.warning("the database does not answer: %s", type(error).__name__)
    message = "the database does not answer, try again"
    return JSONResponse(
        {"detail": {"code": "unavailable", "message": message}},
        status_code=503,
        headers={"Retry-After": "10"},
    )


async def invalid(request: Request, error: Exception) -> Response:
    """Says what is wrong, without what was sent: it may be private, or not even be text."""
    errors = error.errors() if isinstance(error, RequestValidationError) else []
    problems = [{key: one[key] for key in ("loc", "msg", "type")} for one in errors]
    return JSONResponse({"detail": problems[:20]}, status_code=422)


def create_app(cors_origins: list[str], sessions: sessionmaker[Session]) -> FastAPI:
    """Builds the API; cors_origins are the origins of the pages calling it."""
    app = FastAPI(
        title="vps-api",
        description="HTTP API of the application.",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.state.sessions = sessions
    app.state.limiter = Limiter()
    app.add_middleware(
        BodyLimit,
        larger={"/api/building-log/buildings/handover": handover.MAX_FILE},
    )
    app.middleware("http")(not_stored)
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_methods=["*"],
            allow_headers=["Authorization", "Content-Type"],
        )
    app.add_exception_handler(RequestValidationError, invalid)
    for error in (OperationalError, PoolTimeoutError):
        app.add_exception_handler(error, unavailable)

    @app.middleware("http")
    async def no_sniffing(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """The browser must not guess the type of an answer."""
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    app.include_router(router)
    app.include_router(log_router())
    return app


def origins_from_environment() -> list[str]:
    """CORS_ORIGINS: comma-separated origins, none by default."""
    value = os.environ.get("CORS_ORIGINS", "")
    return [origin.strip() for origin in value.split(",") if origin.strip()]


app = create_app(origins_from_environment(), create_sessions(create_engine(os.environ)))
