# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""HTTP API of the application. Every route lives under /api."""

import os
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from vps_api import __version__

router = APIRouter(prefix="/api")


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness and readiness probe."""
    return {"status": "ok"}


@router.get("/version")
def version() -> dict[str, str]:
    """Name and version of the running API."""
    return {"name": "vps-api", "version": __version__}


def create_app(cors_origins: list[str]) -> FastAPI:
    """Builds the API; cors_origins are the origins of the pages calling it."""
    app = FastAPI(
        title="vps-api",
        description="HTTP API of the application.",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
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
    return app


def origins_from_environment() -> list[str]:
    """CORS_ORIGINS: comma-separated origins, none by default."""
    value = os.environ.get("CORS_ORIGINS", "")
    return [origin.strip() for origin in value.split(",") if origin.strip()]


app = create_app(origins_from_environment())
