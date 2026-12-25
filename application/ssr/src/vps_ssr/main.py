# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Server of the web app.

The page is a Jinja2 template: it loads the assets Vite built for the web
app and carries the configuration the app reads when it starts, so one
build of the web app runs in every environment.
"""

import json
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Self

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from vps_ssr import __version__

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


@dataclass(frozen=True)
class Settings:
    """web_dist: the build of the web app (vite build).
    api_url: where the browser reaches the API; empty for the same origin."""

    web_dist: Path
    api_url: str = ""

    @classmethod
    def from_environment(cls) -> Self:
        return cls(
            web_dist=Path(os.environ.get("WEB_DIST", "web/dist")),
            api_url=os.environ.get("API_URL", "").rstrip("/"),
        )


def entry_of(web_dist: Path) -> dict[str, object]:
    """The entry of the Vite manifest: its script and its style sheets."""
    manifest = web_dist / ".vite" / "manifest.json"
    try:
        entry: dict[str, object] = json.loads(manifest.read_text())["index.html"]
    except (OSError, ValueError, KeyError) as error:
        detail = f"the web app is not built: {manifest} is missing or invalid"
        raise HTTPException(status_code=503, detail=detail) from error
    return entry


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="vps-ssr", version=__version__, docs_url=None, redoc_url=None)
    assets = StaticFiles(directory=settings.web_dist / "assets", check_dir=False)
    app.mount("/assets", assets, name="assets")

    @app.middleware("http")
    async def no_sniffing(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """The browser must not guess the type of an answer, the assets included."""
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/health")
    def health() -> dict[str, str]:
        """Liveness and readiness probe."""
        return {"status": "ok"}

    def render(request: Request, ancestors: str) -> Response:
        """The page of the web app, with its configuration, for the sites that may show it."""
        entry = entry_of(settings.web_dist)
        context = {
            "title": "Carafe",
            "script": entry["file"],
            "styles": entry.get("css", []),
            "config": {"apiUrl": settings.api_url, "ssrVersion": __version__},
        }
        # The page only loads its own files, and only calls its origin and the api.
        policy = (
            "default-src 'self'; base-uri 'none'; form-action 'none'; "
            f"frame-ancestors {ancestors}; connect-src 'self' {settings.api_url}"
        )
        headers = {"Content-Security-Policy": policy.strip()}
        return templates.TemplateResponse(
            request, "index.html", context, headers=headers
        )

    @app.get("/", response_class=HTMLResponse)
    def page(request: Request) -> Response:
        """The whole site, that no other one can show in a frame."""
        return render(request, "'none'")

    @app.get("/embed", response_class=HTMLResponse)
    def embed(request: Request) -> Response:
        """One sheet for the frame of any site: it only reads, without anything to click by
        surprise."""
        return render(request, "*")

    return app


app = create_app(Settings.from_environment())
