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
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.orm.exc import StaleDataError
from starlette.exceptions import HTTPException as AnyHTTPException

from vps_auth import __version__
from vps_auth.applications import Reader, with_applications
from vps_auth.background import Worker
from vps_auth.console import access
from vps_auth.console import applications as console_applications
from vps_auth.console import groups as console_groups
from vps_auth.console import log as console_log
from vps_auth.console import people as console_people
from vps_auth.keyring import Keyring
from vps_auth.passwords import Busy
from vps_auth.sending import Sender
from vps_auth.service import (
    CONSOLE_CONNECTIONS,
    INTERNAL_CONNECTIONS,
    KEPT_CONNECTIONS,
    Refusal,
    Service,
    TooMany,
    logger,
)
from vps_auth.vault import Unreadable
from vps_auth.web import challenge, pages, protocol
from vps_auth.web.connections import (
    AGAIN,
    FOR_PEOPLE,
    FOR_PROGRAMS,
    MOST_FOR_ONE,
    MOST_INTERNAL,
    MOST_PUBLIC,
    Gate,
    Limits,
)
from vps_auth.web.context import HEADERS, context, page, redirect

# What programs call, and not people: their errors are in JSON.
IN_JSON = {*FOR_PROGRAMS, *FOR_PEOPLE, "/passkey/options"}


def explain(request: Request, status: int, message: str) -> Response:
    if request.app.state.internal or request.url.path in IN_JSON:
        code = "temporarily_unavailable" if status >= 429 else "invalid_request"
        content = {"error": code, "error_description": message}
        headers = {"Cache-Control": "no-store"}
        response: Response = JSONResponse(content, status, headers)
    elif request.app.state.console:
        response = access.problem(context(request), status, message)
    else:
        response = page(context(request), "error.html", status, message=message)
    if status in {429, 503}:
        response.headers["Retry-After"] = str(AGAIN if status == 503 else 60)
    return response


def create(
    service: Service,
    keyring: Keyring,
    internal: bool = False,
    kept: Service | None = None,
    console: bool = False,
) -> FastAPI:
    """kept: the same service, with connections for who is known here."""
    app = FastAPI(
        title="vps-auth",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        # It would send the browser to the name that the request gives.
        redirect_slashes=False,
        # Each route of the console, the next ones too.
        dependencies=[Depends(access.guard)] if console else None,
    )
    app.state.service, app.state.keyring = service, keyring
    app.state.kept = kept or service
    app.state.internal, app.state.console = internal, console
    behind_proxy = bool(service.settings.address_header) and not internal

    @app.middleware("http")
    async def protect(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        for name, value in HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    # The last one that is added is the first one that runs: a refusal costs little.
    app.add_middleware(Gate, limited=behind_proxy, measured=not console)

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

    @app.exception_handler(Refusal)
    def refused_change(request: Request, error: Refusal) -> Response:
        return explain(request, 409, str(error))

    @app.exception_handler(access.SignInFirst)
    def enter_first(_: Request, error: access.SignInFirst) -> Response:
        return redirect(error.path)

    if internal:
        app.include_router(protocol.internal)
        add_probes(app, service)
    else:
        ours = [
            access.router,
            console_applications.router,
            console_groups.router,
            console_people.router,
            console_log.router,
        ]
        for router in (
            ours if console else [protocol.router, pages.router, challenge.router]
        ):
            app.include_router(router)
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


def serve(public: uvicorn.Server, *others: uvicorn.Server) -> None:
    """Each one with its own threads.

    The applications ask about a token at each request: they must not wait behind the
    passwords that the public port checks.
    """

    def run(server: uvicorn.Server) -> None:
        try:
            server.run()
        finally:
            # One without the others is of no use.
            public.should_exit = True

    threads = [threading.Thread(target=run, args=(server,)) for server in others]
    # uvicorn stops on a signal, then sends it again to who was there before: us.
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: None)
    for thread in threads:
        thread.start()
    try:
        public.run()
    finally:
        for server in others:
            server.should_exit = True
        for thread in threads:
            thread.join()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    service = with_applications(Service.from_environment(os.environ))
    if service.settings.mail is None:
        logger.warning("no email is sent: sign-up and recovery are closed")
    asked = service.with_connections(os.environ, INTERNAL_CONNECTIONS)
    kept = service.with_connections(os.environ, KEPT_CONNECTIONS)
    # The keys that everybody reads do not wait behind the pages.
    keyring = Keyring(kept)
    host = os.environ.get("AUTH_HOST", "127.0.0.1")
    port = int(os.environ.get("AUTH_PORT", "8000"))
    internal_host = os.environ.get("AUTH_INTERNAL_HOST", "127.0.0.1")
    internal_port = int(os.environ.get("AUTH_INTERNAL_PORT", "8001"))
    # Behind a proxy or a sidecar, every connection has the same address.
    alone = bool(service.settings.address_header) or host == "127.0.0.1"
    one = None if alone else MOST_FOR_ONE
    worker = Worker(service, keyring)
    # With the connections that the pages never hold.
    sender = Sender(asked)
    reader = Reader(asked)
    reader.turn()
    for thread in (worker, reader):
        thread.start()
    sender.start()
    internal_keyring = Keyring(asked)
    others = [
        make_server(
            create(asked, internal_keyring, True),
            internal_host,
            internal_port,
            MOST_INTERNAL,
        )
    ]
    if service.settings.console:
        administered = service.with_connections(os.environ, CONSOLE_CONNECTIONS)
        app = create(administered, internal_keyring, console=True)
        console_port = int(os.environ.get("AUTH_CONSOLE_PORT", "8002"))
        others.append(make_server(app, host, console_port, MOST_INTERNAL, one))
    try:
        serve(
            make_server(
                create(service, keyring, kept=kept), host, port, MOST_PUBLIC, one
            ),
            *others,
        )
    finally:
        # The requests are over: nothing more comes.
        sender.stop()
        worker.stop()
        reader.stop()


if __name__ == "__main__":
    main()
