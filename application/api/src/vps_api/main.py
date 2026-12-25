# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""HTTP API of the application. Every route lives under /api."""

import json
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
from vps_api.accroc.limits import Limiter, Workshop
from vps_api.accroc.routes import router as accroc
from vps_api.accroc.schema import TooComplex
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


async def unavailable(request: Request, error: Exception) -> Response:
    """The database is away, or too busy: the client may try again."""
    logger.warning("the database does not answer: %s", type(error).__name__)
    text = "The service is unavailable for a moment. Try again."
    return JSONResponse(
        {"detail": {"code": "unavailable", "message": text}},
        status_code=503,
        headers={"Retry-After": "10"},
    )


async def too_complex(request: Request, error: Exception) -> Response:
    """A description can be small, and take hours to follow."""
    text = "This description is too complex to be analysed."
    detail = {"code": "too_complex", "message": text}
    return JSONResponse({"detail": detail}, status_code=422)


async def invalid(request: Request, error: Exception) -> Response:
    """Says what is wrong, without repeating what was sent: it may not even be text."""
    errors = error.errors() if isinstance(error, RequestValidationError) else []
    problems = [{key: one[key] for key in ("loc", "msg", "type")} for one in errors]
    text = json.dumps({"detail": problems[:20]}, default=str)
    return Response(text, 422, media_type="application/json")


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
    app.state.workshop = Workshop()
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_methods=["*"],
            allow_headers=["Authorization", "Content-Type"],
        )
    app.add_exception_handler(RequestValidationError, invalid)
    app.add_exception_handler(TooComplex, too_complex)
    for error in (OperationalError, PoolTimeoutError):
        app.add_exception_handler(error, unavailable)

    @app.middleware("http")
    async def protect(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """The browser must not guess the type of an answer, and no cache keeps it."""
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    app.include_router(router)
    app.include_router(accroc)
    return app


def origins_from_environment() -> list[str]:
    """CORS_ORIGINS: comma-separated origins, none by default."""
    value = os.environ.get("CORS_ORIGINS", "")
    return [origin.strip() for origin in value.split(",") if origin.strip()]


app = create_app(origins_from_environment(), create_sessions(create_engine(os.environ)))
