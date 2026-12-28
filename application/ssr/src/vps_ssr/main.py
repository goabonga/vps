# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Server of the web app.

The page is a Jinja2 template: it loads the assets Vite built for the web
app and carries the configuration the app reads when it starts, so one
build of the web app runs in every environment.
"""

import json
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from vps_ssr import __version__
from vps_ssr.sign_in.settings import SignInSettings

if TYPE_CHECKING:
    from vps_ssr.sign_in.routes import World

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")


@dataclass(frozen=True)
class Settings:
    """web_dist: the build of the web app (vite build).
    api_url: where the browser reaches the API; empty for the same origin.
    sign_in: what people sign in with; None when nobody does."""

    web_dist: Path
    api_url: str = ""
    sign_in: SignInSettings | None = None

    @property
    def page_api_url(self) -> str:
        """With the sign-in, the page only calls its own server, which calls the API."""
        return "" if self.sign_in else self.api_url

    @classmethod
    def from_environment(cls) -> Self:
        return cls(
            web_dist=Path(os.environ.get("WEB_DIST", "web/dist")),
            api_url=os.environ.get("API_URL", "").rstrip("/"),
            sign_in=SignInSettings.from_environment(os.environ),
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


def create_app(settings: Settings, world: "World | None" = None) -> FastAPI:
    """world: what the sign-in calls, for the tests."""

    @asynccontextmanager
    async def with_sign_in(app: FastAPI) -> AsyncIterator[None]:
        if settings.sign_in is None:
            yield
            return
        from vps_ssr.sign_in.routes import World, open_desk

        async with open_desk(settings.sign_in, world or World()) as app.state.desk:
            yield

    app = FastAPI(
        title="vps-ssr",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        lifespan=with_sign_in,
    )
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

    # What the page offers. Nothing about who signed in: the page is the same for everybody.
    with_account = (
        {"signUp": settings.sign_in.sign_up, "onPage": settings.sign_in.on_page}
        if settings.sign_in
        else {}
    )
    if settings.sign_in:
        # What nobody uses takes no memory.
        from vps_ssr.sign_in.routes import World, add_sign_in

        add_sign_in(app, settings.sign_in, world or World())
        if settings.sign_in.on_page:
            from vps_ssr.sign_in.page import add_page

            add_page(app)

    @app.get("/health")
    def health() -> dict[str, str]:
        """Liveness and readiness probe."""
        return {"status": "ok"}

    @app.get("/", response_class=HTMLResponse)
    def page(request: Request) -> Response:
        """The page of the web app, with its configuration."""
        entry = entry_of(settings.web_dist)
        context = {
            "title": "vps",
            "script": entry["file"],
            "styles": entry.get("css", []),
            "config": {
                "apiUrl": settings.page_api_url,
                "ssrVersion": __version__,
                **with_account,
            },
        }
        # A password may be typed there: the page only runs its own files, never makes HTML
        # from a text, sends nothing by a form, and only calls its origin and the api.
        policy = (
            "default-src 'none'; script-src 'self'; style-src 'self'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors 'none'; "
            "require-trusted-types-for 'script'; trusted-types 'none'; "
            f"connect-src 'self' {settings.page_api_url}"
        )
        headers = {"Content-Security-Policy": policy.strip()}
        return templates.TemplateResponse(
            request, "index.html", context, headers=headers
        )

    return app


app = create_app(Settings.from_environment())
