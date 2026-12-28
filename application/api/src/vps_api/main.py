# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""HTTP API of the application. Every route lives under /api."""

import logging
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from vps_api import __version__
from vps_api.accounts import PRIVATE, Accounts, Person, SignedIn, has_role, signed_in
from vps_api.database import DatabaseSession
from vps_bdd.engine import create_engine, create_sessions

logger = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api")
# For somebody who signed in: the router asks for it, so a route that forgets it is not public.
# These routes only exist when the api knows the accounts.
personal = APIRouter(
    prefix="/api",
    dependencies=[Depends(signed_in)],
    responses={
        401: {"description": "Nobody signed in, or the token is over"},
        503: {"description": "The accounts do not answer"},
    },
)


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


@personal.get("/me")
def me(person: SignedIn, response: Response) -> dict[str, str | list[str]]:
    """Who calls, and their roles in this API."""
    response.headers.update(PRIVATE)
    return {"id": person.id, "roles": sorted(person.roles)}


@personal.get("/admin", responses={403: {"description": "Without the role admin"}})
def admin(
    _: Annotated[Person, Depends(has_role("admin"))], response: Response
) -> dict[str, str]:
    """Only answers to an administrator of this API."""
    response.headers.update(PRIVATE)
    return {"status": "ok"}


def create_app(
    cors_origins: list[str],
    sessions: sessionmaker[Session],
    accounts: Accounts | None = None,
) -> FastAPI:
    """Builds the API; cors_origins are the origins of the pages calling it.

    accounts say who calls. Without them, nothing needs somebody who signed in.
    """

    @asynccontextmanager
    async def with_accounts(app: FastAPI) -> AsyncIterator[None]:
        if accounts is None:
            yield
            return
        app.state.accounts = accounts
        async with accounts.open() as app.state.accounts_client:
            yield

    app = FastAPI(
        title="vps-api",
        description="HTTP API of the application.",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        # Nobody signs in from the documentation.
        swagger_ui_oauth2_redirect_url=None,
        openapi_url="/api/openapi.json",
        lifespan=with_accounts,
    )
    app.state.sessions = sessions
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
    if accounts:
        app.include_router(personal)
    return app


def origins_from_environment() -> list[str]:
    """CORS_ORIGINS: comma-separated origins, none by default."""
    value = os.environ.get("CORS_ORIGINS", "")
    return [origin.strip() for origin in value.split(",") if origin.strip()]


app = create_app(
    origins_from_environment(),
    create_sessions(create_engine(os.environ)),
    Accounts.from_environment(os.environ),
)
# Try which tests this file starts.
