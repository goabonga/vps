# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""HTTP API of the application. Every route lives under /api."""

import logging
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from vps_api import __version__
from vps_api.carafe import routes as carafe
from vps_api.carafe.copies import Copies
from vps_api.carafe.hubeau import HubEau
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


def create_app(
    cors_origins: list[str],
    sessions: sessionmaker[Session],
    source: Callable[[], HubEau] | None = None,
) -> FastAPI:
    """Builds the API; cors_origins are the origins of the pages calling it.

    source opens the public service of the water analyses: without it, nothing is asked.
    """
    copies = Copies(sessions, source)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        copies.stop()

    app = FastAPI(
        title="vps-api",
        description="HTTP API of the application.",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.sessions = sessions
    app.state.copies = copies
    # A sheet is a list of hundreds of results.
    app.add_middleware(GZipMiddleware, minimum_size=2000)
    if cors_origins:
        app.add_middleware(
            CORSMiddleware, allow_origins=cors_origins, allow_methods=["*"]
        )

    @app.middleware("http")
    async def no_sniffing(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """The browser must not guess the type of an answer."""
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    app.include_router(router)
    app.include_router(carafe.router)
    return app


def origins_from_environment() -> list[str]:
    """CORS_ORIGINS: comma-separated origins, none by default."""
    value = os.environ.get("CORS_ORIGINS", "")
    return [origin.strip() for origin in value.split(",") if origin.strip()]


def source_from_environment() -> Callable[[], HubEau] | None:
    """HUBEAU_ENABLED: "true" to ask hubeau.eaufrance.fr, off by default."""
    return HubEau if os.environ.get("HUBEAU_ENABLED") == "true" else None


app = create_app(
    origins_from_environment(),
    create_sessions(create_engine(os.environ)),
    source_from_environment(),
)
