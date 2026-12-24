# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""HTTP API of the application. Every route lives under /api."""

import asyncio
import contextlib
import logging
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import replace

import httpx
from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.orm import Session, sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException

from vps_api import __version__
from vps_api.chevetre import billing, profile, shop, sign_in
from vps_api.chevetre.accounts import HEADER
from vps_api.chevetre.context import context_of
from vps_api.chevetre.limits import BodyLimit
from vps_api.chevetre.settings import Settings
from vps_api.database import DatabaseSession
from vps_api.inference import jobs, media, page, v1
from vps_api.inference.engine import Engine
from vps_api.inference.errors import PREFIX, ApiError
from vps_api.inference.keeper import Keepers
from vps_api.inference.settings import WORDING
from vps_api.inference.settings import Settings as InferenceSettings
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


async def invalid(request: Request, error: Exception) -> Response:
    """Says what is wrong, without what was sent: it may be private, or not even be text."""
    errors = error.errors() if isinstance(error, RequestValidationError) else []
    if request.url.path.startswith(PREFIX):
        where = ".".join(str(one) for one in errors[0]["loc"][1:]) if errors else ""
        said = errors[0]["msg"] if errors else "this request is not understood"
        return ApiError(400, "invalid_request", said, where or None).response
    problems = [{key: one[key] for key in ("loc", "msg", "type")} for one in errors]
    return JSONResponse({"detail": problems}, status_code=422)


async def unavailable(request: Request, error: Exception) -> Response:
    """The database is away, or too busy: the client may try again."""
    logger.warning("the database does not answer: %s", type(error).__name__)
    detail = {"code": "unavailable", "message": "the database does not answer"}
    return JSONResponse({"detail": detail}, 503, headers={"Retry-After": "10"})


async def refused(request: Request, error: Exception) -> Response:
    """An error of the inference, in the format of OpenAI."""
    assert isinstance(error, ApiError)  # noqa: S101 - it is only called for them
    return error.response


async def problem(request: Request, error: Exception) -> Response:
    """The other errors: the programs that call the inference expect one format."""
    assert isinstance(error, StarletteHTTPException)  # noqa: S101 - it is only called for them
    if not request.url.path.startswith(PREFIX):
        return await http_exception_handler(request, error)
    detail: dict[str, str] = error.detail if isinstance(error.detail, dict) else {}
    code = str(detail.get("code", "error")).replace("-", "_")
    said = ApiError(error.status_code, code, str(detail.get("message", error.detail)))
    return said.response


@asynccontextmanager
async def working(app: FastAPI) -> AsyncIterator[None]:
    """Keeps the Spaces and does the jobs, while there is something to compute with."""
    engine: Engine = app.state.inference
    keepers = Keepers(engine.sessions, engine.settings)
    runner = None
    if engine.settings.hosts:
        keepers.start()
        runner = asyncio.create_task(jobs.Runner(engine, app.state.chevetre).run())
    yield
    if runner:
        runner.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await runner
    await asyncio.to_thread(keepers.stop)
    await engine.client.aclose()


def create_app(
    cors_origins: list[str],
    sessions: sessionmaker[Session],
    settings: Settings | None = None,
    inference: InferenceSettings | None = None,
) -> FastAPI:
    """Builds the API; cors_origins are the origins of the pages calling it."""
    app = FastAPI(
        title="vps-api",
        description="HTTP API of the application.",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=working,
    )
    app.state.sessions = sessions
    app.state.chevetre = context_of(settings or Settings())
    app.state.inference = Engine(
        sessions,
        inference or InferenceSettings(),
        # No proxy nor redirection: the token of the calls goes where the settings say.
        httpx.AsyncClient(timeout=httpx.Timeout(None, connect=10), trust_env=False),
        shop=app.state.chevetre,
    )
    app.add_middleware(BodyLimit)
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_methods=["*"],
            allow_headers=["Content-Type", HEADER],
            # The cookie of Chevetre.
            allow_credentials=True,
            # What the page tells of a picture that was tried.
            expose_headers=["Retry-After", "X-Credits", "X-Report"],
        )

    @app.middleware("http")
    async def no_sniffing(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """The browser must not guess the type of an answer, nor keep the ones of a person."""
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    app.add_exception_handler(RequestValidationError, invalid)
    app.add_exception_handler(ApiError, refused)
    app.add_exception_handler(StarletteHTTPException, problem)
    for error in (OperationalError, PoolTimeoutError):
        app.add_exception_handler(error, unavailable)
    app.include_router(router)
    for module in (shop, sign_in, billing, profile):
        app.include_router(module.router, prefix="/api/chevetre", tags=["chevetre"])
    app.include_router(v1.router, prefix="/api/v1", tags=["inference"])
    app.include_router(media.router, prefix="/api/v1", tags=["inference"])
    app.include_router(jobs.router, prefix="/api/v1", tags=["inference"])
    for module in (v1, media):
        app.include_router(module.router, prefix=v1.TRY, include_in_schema=False)
    app.include_router(page.router, prefix="/api/inference", tags=["page"])
    return app


def origins_from_environment() -> list[str]:
    """CORS_ORIGINS: comma-separated origins, none by default."""
    value = os.environ.get("CORS_ORIGINS", "")
    return [origin.strip() for origin in value.split(",") if origin.strip()]


app = create_app(
    origins_from_environment(),
    create_sessions(create_engine(os.environ)),
    replace(
        Settings.from_environment(os.environ, origins_from_environment()),
        wording=WORDING,
    ),
    InferenceSettings.from_environment(os.environ),
)
