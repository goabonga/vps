# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Runs the service: what the public reaches on one port, what only we reach on another."""

import json
import logging
import os
import signal
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.orm.exc import StaleDataError
from starlette.exceptions import HTTPException as AnyHTTPException

from vps_auth import __version__
from vps_auth.background import Worker
from vps_auth.keyring import Keyring
from vps_auth.passwords import Busy
from vps_auth.service import Service, TooMany, logger
from vps_auth.vault import Unreadable
from vps_auth.web import pages, protocol
from vps_auth.web.connections import (
    MOST_FOR_ONE,
    MOST_INTERNAL,
    MOST_PUBLIC,
    Gate,
    Limits,
)
from vps_auth.web.context import context, page, policy, redirect

# What programs call, and not people: their errors are in JSON.
FOR_PROGRAMS = {
    *("/token", "/revoke", "/userinfo"),
    *("/device_authorization", "/passkey/options"),
}
HEADERS = {
    "Content-Security-Policy": policy(),
    "Cross-Origin-Opener-Policy": "same-origin",
    # Not "no-referrer": the browser would hide the origin of our own forms.
    "Referrer-Policy": "same-origin",
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}


def explain(request: Request, status: int, message: str) -> Response:
    if request.app.state.internal or request.url.path in FOR_PROGRAMS:
        code = "temporarily_unavailable" if status >= 429 else "invalid_request"
        content = {"error": code, "error_description": message}
        return JSONResponse(content, status, headers={"Cache-Control": "no-store"})
    return page(context(request), "error.html", status, message=message)


def create(service: Service, keyring: Keyring, internal: bool = False) -> FastAPI:
    app = FastAPI(
        title="vps-auth",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        # It would send the browser to the name that the request gives.
        redirect_slashes=False,
    )
    app.state.service, app.state.keyring = service, keyring
    app.state.internal = internal
    behind_proxy = bool(service.settings.address_header) and not internal
    app.add_middleware(
        Gate, address=(lambda call: context(call).address) if behind_proxy else None
    )

    @app.middleware("http")
    async def protect(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        for name, value in HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    @app.exception_handler(AnyHTTPException)
    def refused(request: Request, error: AnyHTTPException) -> Response:
        response = explain(request, error.status_code, str(error.detail))
        response.headers.update(error.headers or {})
        return response

    @app.exception_handler(TooMany)
    def too_many(request: Request, _: TooMany) -> Response:
        return explain(request, 429, "Too many tries. Wait a little, then try again.")

    @app.exception_handler(Busy)
    @app.exception_handler(OperationalError)
    @app.exception_handler(PoolTimeout)
    @app.exception_handler(IntegrityError)
    @app.exception_handler(StaleDataError)
    def unavailable(request: Request, error: Exception) -> Response:
        """Nothing is accepted without the database.

        IntegrityError, StaleDataError: a session that ended while it was used.
        """
        logger.error(json.dumps({"event": "unavailable", "why": type(error).__name__}))
        return explain(request, 503, "The service does not answer now. Try again soon.")

    @app.exception_handler(Unreadable)
    def unreadable(request: Request, _: Unreadable) -> Response:
        """Already told in the log. What cannot be read is refused, never passed over."""
        text = "Your account cannot be checked now. Tell who runs the service."
        return explain(request, 503, text)

    @app.exception_handler(pages.SignInFirst)
    def sign_in_first(_: Request, error: pages.SignInFirst) -> Response:
        return redirect(error.path)

    if internal:
        app.include_router(protocol.internal)
        add_probes(app, service)
    else:
        app.include_router(protocol.router)
        app.include_router(pages.router)
        assets = Path(pages.__file__).parent / "assets"
        app.mount("/assets", StaticFiles(directory=assets))
    return app


def add_probes(app: FastAPI, service: Service) -> None:
    @app.get("/health")
    def health() -> dict[str, str]:
        """Liveness: a restart would not bring the database back, so it is not asked."""
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict[str, str]:
        try:
            with service.sessions() as db:
                db.execute(text("SELECT 1"))
        except SQLAlchemyError as error:
            raise HTTPException(503, "the database does not answer") from error
        return {"status": "ok"}

    @app.get("/metrics")
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


def make_server(
    app: FastAPI, host: str, port: int, most: int, one: int | None = None
) -> uvicorn.Server:
    config = Limits(
        app,
        most,
        one,
        host=host,
        port=port,
        server_header=False,
        # The address of who calls is read in one place: Context.address.
        proxy_headers=False,
        access_log=False,
        log_config=None,
        timeout_graceful_shutdown=20,
    )
    return uvicorn.Server(config)


def serve(public: uvicorn.Server, internal: uvicorn.Server) -> None:
    """Each one with its own threads.

    The applications ask about a token at each request: they must not wait behind the
    passwords that the public port checks.
    """

    def run_internal() -> None:
        try:
            internal.run()
        finally:
            # One without the other is of no use.
            public.should_exit = True

    other = threading.Thread(target=run_internal, name="internal")
    # uvicorn stops on a signal, then sends it again to who was there before: us.
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: None)
    other.start()
    try:
        public.run()
    finally:
        internal.should_exit = True
        other.join()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    service = Service.from_environment(os.environ)
    if service.settings.mail is None:
        logger.warning("no email is sent: sign-up and recovery are closed")
    keyring, asked = Keyring(service), service.for_applications(os.environ)
    host = os.environ.get("AUTH_HOST", "127.0.0.1")
    port = int(os.environ.get("AUTH_PORT", "8000"))
    internal_host = os.environ.get("AUTH_INTERNAL_HOST", "127.0.0.1")
    internal_port = int(os.environ.get("AUTH_INTERNAL_PORT", "8001"))
    # Behind a proxy or a sidecar, every connection has the same address.
    alone = bool(service.settings.address_header) or host == "127.0.0.1"
    one = None if alone else MOST_FOR_ONE
    worker = Worker(service, keyring)
    worker.start()
    try:
        serve(
            make_server(create(service, keyring), host, port, MOST_PUBLIC, one),
            make_server(
                create(asked, Keyring(asked), True),
                internal_host,
                internal_port,
                MOST_INTERNAL,
            ),
        )
    finally:
        worker.stop()


if __name__ == "__main__":
    main()
