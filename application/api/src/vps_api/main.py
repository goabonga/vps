# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""HTTP API of the application. Every route lives under /api."""

import logging
import os
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from vps_api import __version__, escales
from vps_api.database import DatabaseSession
from vps_api.limits import BodyLimit
from vps_bdd.engine import create_engine, create_sessions

logger = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api")
router.include_router(escales.router)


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


def database_failed(_: Request, error: Exception) -> JSONResponse:
    """A clear answer instead of a 500, for the routes that need the database."""
    logger.error("the database failed", exc_info=error)
    return JSONResponse({"detail": "the database does not answer"}, 503)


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
    app.state.releases = escales.Releases(sessions)
    app.add_middleware(BodyLimit, size=64 * 1024)
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_methods=["*"],
            allow_headers=["Authorization"],
        )
    app.add_exception_handler(SQLAlchemyError, database_failed)

    @app.middleware("http")
    async def no_sniffing(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """The browser must not guess the type of an answer."""
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    app.include_router(router)
    return app


def origins_from_environment() -> list[str]:
    """CORS_ORIGINS: comma-separated origins, none by default."""
    value = os.environ.get("CORS_ORIGINS", "")
    return [origin.strip() for origin in value.split(",") if origin.strip()]


app = create_app(origins_from_environment(), create_sessions(create_engine(os.environ)))
