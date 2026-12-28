# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the browser, and the accounts, call to sign in and out, and the way to the api."""

import asyncio
import json
import logging
import re
import secrets
import ssl
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs

import httpx
from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from redis.asyncio import Redis

from vps_ssr.sign_in import Invalid, Unavailable
from vps_ssr.sign_in.provider import Provider, Refused, Tokens, Unsure
from vps_ssr.sign_in.sealing import Sealer, digest
from vps_ssr.sign_in.sessions import LONGEST, Session, Sessions, connect, used
from vps_ssr.sign_in.settings import Files, SignInSettings

logger = logging.getLogger("uvicorn.error")
templates = Jinja2Templates(directory=Path(__file__).parents[1] / "templates")

# "__Host-": the browser refuses one that another subdomain sets, or that did not come in HTTPS.
SESSION, STARTED = "__Host-vps-session", "__Host-vps-sign-in"
# Beside a session that was opened on our page: the accounts have none in this browser.
HERE = "__Host-vps-here"
STARTED_LASTS = 600
# The header of the calls of our page. A form cannot send it, and the script of another origin
# would have to ask first: nobody answers.
FROM_PAGE = "X-Vps-Page"
# A path of this site: what a browser would read as another one is refused.
LOCAL_PATH = re.compile(r"/(?!/)[A-Za-z0-9._~!$&'()*+,;=:@%/?-]{0,511}")
# What the browser may ask the api through this server, and with whose name.
PUBLIC, PERSONAL = ("/api/health", "/api/version"), ("/api/me",)
LARGEST_ANSWER, LARGEST_NOTICE = 1024 * 1024, 16 * 1024
# Seconds. The api itself gives up on the accounts after 2.
API_LASTS, NOTICE_LASTS = 10.0, 5.0
# A token that ends sooner is renewed first, and this is how long a request waits for it.
MARGIN, PATIENCE = 30, 8.0
PRIVATE = {"Cache-Control": "no-store"}
MESSAGE_POLICY = (
    "default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
HEADERS = {
    # An address with a code in it is told to nobody.
    "Referrer-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
}

router = APIRouter(include_in_schema=False)


class NotOurPage(Exception):
    """A call that the script of our page did not make."""


@dataclass
class Desk:
    """What the routes share."""

    settings: SignInSettings
    sessions: Sessions
    provider: Provider
    api: httpx.AsyncClient
    clock: Callable[[], float] = time.time

    # A sign-in that started stays in the browser: anybody can start one, and Redis would have
    # to keep them all. It is encrypted there, bound to this browser, and lasts ten minutes. The
    # code that ends it works once, for the accounts.

    def start(self, back: str, previous: str) -> Response:
        started = {name: secrets.token_urlsafe(32) for name in ("state", "nonce")}
        verifier = secrets.token_urlsafe(48)
        address = self.provider.authorization(**started, verifier=verifier)
        content = {**started, "verifier": verifier, "back": back, "at": self.clock()}
        # The session that this one replaces: the browser may not say it when it comes back.
        content["previous"] = digest(previous) if previous else ""
        sealer = Sealer.read(self.settings.keys_file)
        sealed = sealer.seal(json.dumps(content).encode(), "sign-in").hex()
        response = redirect(address)
        # Lax: the accounts may be another site, which brings the browser back.
        self.set_cookie(response, STARTED, sealed, STARTED_LASTS, strict=False)
        return response

    def started(self, request: Request) -> dict[str, str]:
        try:
            sealed = bytes.fromhex(request.cookies.get(STARTED, ""))
        except ValueError as error:
            raise Invalid("this sign-in did not start here") from error
        sealer = Sealer.read(self.settings.keys_file)
        content = json.loads(sealer.open(sealed, "sign-in"))
        if not 0 <= self.clock() - content.pop("at") < STARTED_LASTS:
            raise Invalid("this sign-in started too long ago")
        found: dict[str, str] = content
        return found

    async def finish(self, request: Request) -> tuple[str, str]:
        """The identifier of the new session, and where the person was."""
        started = self.started(request)
        values = {}
        for name in ("state", "iss", "code"):
            given = request.query_params.getlist(name)
            values[name] = given[0] if len(given) == 1 else ""
        # Before anything is sent. RFC 9207, 2.4: the answer of another provider is not ours.
        if not same(values["state"], started["state"]):
            raise Invalid("this answer is for another sign-in")
        if not same(values["iss"], self.settings.issuer):
            raise Invalid("this answer is not from the accounts")
        if not values["code"]:
            raise Refused
        tokens = await self.provider.exchange(values["code"], started["verifier"])
        identifier = await self.open(tokens, started["nonce"])
        if started["previous"]:
            await self.sessions.end_named(started["previous"])
        return identifier, started["back"]

    async def open(self, tokens: Tokens, nonce: str) -> str:
        """The identifier of a new session, once it is known whose it is."""
        try:
            claims = await self.provider.read_identity(tokens.id_token, nonce)
            now = self.clock()
            session = self.opened(tokens, claims["sub"], claims["sid"], now)
            return await self.sessions.create(session)
        except (Invalid, Unavailable):
            await self.provider.revoke(tokens.refresh_token)
            raise

    async def leave(self, identifier: str) -> None:
        """Ends a session, and gives its tokens back."""
        session = await self.sessions.find(identifier)
        if session:
            await self.sessions.end(identifier, session.person)
            await self.provider.revoke(session.refresh_token or session.access_token)

    @staticmethod
    def opened(tokens: Tokens, person: str, sid: str, now: float) -> Session:
        return Session(
            person=person,
            sid=sid,
            access_token=tokens.access_token,
            refresh_token=tokens.refresh_token,
            expires_at=now + tokens.lasts,
            created_at=now,
            renewed_at=now,
        )

    async def current(self, identifier: str) -> Session | None:
        """The session, with a token that still lasts. None when it is over."""
        end = time.monotonic() + PATIENCE
        while time.monotonic() < end:
            session = await self.sessions.find(identifier)
            if session is None or session.expires_at - self.clock() > MARGIN:
                return session
            if await self.sessions.take_turn(identifier):
                try:
                    return await self.renew(identifier)
                finally:
                    await self.sessions.give_turn(identifier)
            await asyncio.sleep(0.1)
        raise Unavailable("another request renews the tokens")

    async def renew(self, identifier: str) -> Session | None:
        """One request at a time. A refresh token works once: used twice, the accounts take it
        for a stolen one, and end everything. So it leaves the session before it is sent."""
        session = await self.sessions.find(identifier)
        if session is None or session.expires_at - self.clock() > MARGIN:
            return session
        if session.refresh_token is None:
            # Somebody stopped in the middle: nobody knows whether it was used.
            await self.sessions.end(identifier, session.person)
            return None
        if not await self.sessions.replace(identifier, used(session)):
            return None
        try:
            tokens = await self.provider.renew(session.refresh_token)
        except Unavailable:
            await self.sessions.replace(identifier, session)
            raise
        except (Refused, Unsure) as error:
            logger.info("a session ends: %s", type(error).__name__)
            await self.sessions.end(identifier, session.person)
            return None
        now = self.clock()
        renewed = self.opened(tokens, session.person, session.sid, now)
        renewed = Session(**{**vars(renewed), "created_at": session.created_at})
        if not await self.sessions.replace(identifier, renewed):
            # The person signed out meanwhile.
            await self.provider.revoke(tokens.refresh_token)
            return None
        return renewed

    async def ask_api(self, path: str, session: Session | None) -> Response:
        """Only what is written here goes: no header, cookie nor question of the browser."""
        headers = {"Accept": "application/json"}
        if session:
            headers["Authorization"] = f"Bearer {session.access_token}"
        content = b""
        try:
            async with (
                asyncio.timeout(API_LASTS),
                self.api.stream("GET", path, headers=headers) as answer,
            ):
                async for part in answer.aiter_bytes():
                    content += part
                    if len(content) > LARGEST_ANSWER:
                        raise Unavailable("the api: the answer is too large")
        except (httpx.HTTPError, OSError) as error:
            raise Unavailable(f"the api: {type(error).__name__}") from error
        kind = answer.headers.get("content-type", "").partition(";")[0]
        if answer.is_redirect or kind != "application/json":
            raise Unavailable("the api: this is not an answer")
        return Response(content, answer.status_code, PRIVATE, "application/json")

    def set_cookie(
        self, response: Response, name: str, value: str, lasts: int, strict: bool = True
    ) -> None:
        response.set_cookie(
            name,
            value,
            max_age=lasts,
            path="/",
            secure=True,
            httponly=True,
            samesite="strict" if strict else "lax",
        )


def same(given: str, wanted: str) -> bool:
    return secrets.compare_digest(
        given.encode("utf-8", "surrogatepass"), wanted.encode()
    )


def redirect(address: str) -> Response:
    return RedirectResponse(address, 303, PRIVATE)


def drop(response: Response, *names: str) -> Response:
    for name in names:
        response.delete_cookie(name, path="/", secure=True, httponly=True)
    return response


def message(request: Request, status: int, text: str) -> Response:
    """A page that says why, without anything of what was sent."""
    headers = {**PRIVATE, "Content-Security-Policy": MESSAGE_POLICY}
    return templates.TemplateResponse(
        request, "message.html", {"text": text}, status, headers
    )


def desk_of(request: Request) -> Desk:
    desk: Desk = request.app.state.desk
    return desk


def check_page(request: Request) -> None:
    """Only the script of our page calls. SameSite is not enough: the other names of the
    domain are the same site."""
    origin = request.headers.get("origin")
    ours = desk_of(request).settings.address
    # A browser says the origin of each call that changes something, and not of a GET here.
    if origin != ours and (origin is not None or request.method != "GET"):
        raise NotOurPage
    if request.headers.get("sec-fetch-site") != "same-origin":
        raise NotOurPage
    if request.headers.get(FROM_PAGE) != "1":
        raise NotOurPage


def check_visit(request: Request) -> None:
    """A link of our page, or an address that the person typed: another site does not start a
    sign-in, which would replace the one that is going on."""
    if request.headers.get("sec-fetch-site") not in {"same-origin", "none"}:
        raise NotOurPage


@router.get("/sign-in")
async def sign_in(request: Request, back: str = "/") -> Response:
    check_visit(request)
    back = back if LOCAL_PATH.fullmatch(back) else "/"
    return desk_of(request).start(back, request.cookies.get(SESSION, ""))


@router.get("/sign-up")
async def sign_up(request: Request) -> Response:
    """The accounts open one, and send an email: the person comes back to sign in."""
    check_visit(request)
    settings = desk_of(request).settings
    if not settings.sign_up:
        return message(request, 404, "Accounts are opened by invitation.")
    return redirect(f"{settings.issuer}/sign-up")


@router.get("/sign-in/back")
async def back(request: Request) -> Response:
    """OpenID Connect Core, 3.1.2.5. Always a new identifier: none can be fixed before."""
    desk = desk_of(request)
    try:
        identifier, path = await desk.finish(request)
    except (Invalid, Refused) as error:
        logger.info("a sign-in was refused: %s", error or "by the accounts")
        text = "This sign-in was refused, or it is over. Start again."
        return drop(message(request, 400, text), STARTED)
    except Unavailable as error:
        logger.warning("nobody signs in: %s", error)
        text = "The sign-in does not answer now. Start again in a few minutes."
        return drop(message(request, 503, text), STARTED)
    response = drop(redirect(path), STARTED, HERE)
    # Strict: no page of another site opens anything with it. Our page asks who signed in with
    # a call of its own, so coming from another site does not hide it.
    desk.set_cookie(response, SESSION, identifier, LONGEST)
    return response


@router.post("/sign-out")
async def sign_out(request: Request) -> Response:
    """Ends the session here, then says where the one of the accounts ends, if there is one."""
    check_page(request)
    desk, identifier = desk_of(request), request.cookies.get(SESSION, "")
    try:
        await desk.leave(identifier)
    except Unavailable as error:
        logger.warning("a session was not ended: %s", error)
        # This browser forgets it. It ends by itself within an hour.
        return drop(unavailable(), SESSION, HERE)
    here = HERE in request.cookies
    after = "" if here else desk.provider.end_of_session()
    return drop(JSONResponse({"next": after}, headers=PRIVATE), SESSION, HERE)


@router.post("/sign-in/ended")
async def ended(request: Request) -> Response:
    """OpenID Connect Back-Channel Logout, 2.5: the accounts say that a session is over.

    Only their signature is trusted, not who calls.
    """
    desk = desk_of(request)
    try:
        claims = await desk.provider.read_logout(await read_notice(request))
        lasts = max(int(claims["exp"] - desk.clock()), 0) + 60
        if not await desk.sessions.first_time(claims["jti"], lasts):
            raise Invalid("it was read before")
        count = await desk.sessions.end_all(claims["sid"], claims["sub"])
    except Invalid as error:
        logger.warning("a notice of the accounts was refused: %s", error)
        return JSONResponse({"error": "invalid_request"}, 400, PRIVATE)
    except Unavailable as error:
        logger.warning("a notice of the accounts waits: %s", error)
        return unavailable()
    logger.info("the accounts ended %s sessions", count)
    return Response(status_code=200, headers=PRIVATE)


async def read_notice(request: Request) -> str:
    kind = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if kind != "application/x-www-form-urlencoded":
        raise Invalid("not a form")
    content = b""
    try:
        async with asyncio.timeout(NOTICE_LASTS):
            async for part in request.stream():
                content += part
                if len(content) > LARGEST_NOTICE:
                    raise Invalid("too long")
        values = parse_qs(content.decode("ascii"), max_num_fields=10)
    except (TimeoutError, ValueError) as error:
        raise Invalid("it cannot be read") from error
    found = values.get("logout_token", [])
    if len(found) != 1:
        raise Invalid("no token")
    return found[0]


def unavailable() -> Response:
    headers = {**PRIVATE, "Retry-After": "5"}
    return JSONResponse({"detail": "this does not answer now"}, 503, headers)


def signed_out() -> Response:
    return JSONResponse({"detail": "nobody signed in"}, 401, PRIVATE)


async def public(request: Request) -> Response:
    """What the api says to everybody. Nobody's name goes with it."""
    return await desk_of(request).ask_api(request.scope["route"].path, None)


async def personal(request: Request) -> Response:
    check_page(request)
    desk, identifier = desk_of(request), request.cookies.get(SESSION, "")
    if not identifier:
        return signed_out()
    session = await desk.current(identifier)
    if session is None:
        return drop(signed_out(), SESSION)
    answer = await desk.ask_api(request.scope["route"].path, session)
    if answer.status_code == 401:
        # The accounts say that it is over: a disabled account, a session that they ended.
        await desk.sessions.end(identifier, session.person)
        return drop(signed_out(), SESSION)
    return answer


for path in PUBLIC:
    router.add_api_route(path, public, methods=["GET"])
for path in PERSONAL:
    router.add_api_route(path, personal, methods=["GET"])


class WithoutQuestion(logging.Filter):
    """The address of a request is written without its question: the one that ends a sign-in has
    a code."""

    def filter(self, record: logging.LogRecord) -> bool:
        arguments = record.args
        if isinstance(arguments, tuple) and len(arguments) == 5:
            path = str(arguments[2]).partition("?")[0]
            record.args = (*arguments[:2], path, *arguments[3:])
        return True


def trusted(files: Files) -> ssl.SSLContext:
    context = ssl.create_default_context(cafile=files.ca)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(files.certificate, files.key)
    return context


class Internal(httpx.AsyncHTTPTransport):
    """To the api, in mutual TLS. A renewed certificate is used at the next connection."""

    def __init__(self, files: Files, limits: httpx.Limits) -> None:
        self.files, self.context = files, trusted(files)
        self.read_at = self.written_at()
        super().__init__(verify=self.context, limits=limits, trust_env=False)

    def written_at(self) -> int:
        return Path(self.files.certificate).stat().st_mtime_ns

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if (written_at := self.written_at()) != self.read_at:
            self.context.load_cert_chain(self.files.certificate, self.files.key)
            self.read_at = written_at
        return await super().handle_async_request(request)


@dataclass(frozen=True)
class World:
    """What is out of this server. The tests put their own there."""

    accounts: httpx.AsyncBaseTransport | None = None
    api: httpx.AsyncBaseTransport | None = None
    redis: Redis | None = None
    clock: Callable[[], float] = time.time


@asynccontextmanager
async def open_desk(settings: SignInSettings, world: World) -> AsyncIterator[Desk]:
    limits = httpx.Limits(max_connections=20, keepalive_expiry=3)
    internal = Internal(settings.internal, limits) if settings.internal else None
    authority = (
        ssl.create_default_context(cafile=settings.issuer_ca)
        if settings.issuer_ca
        else True
    )
    # Neither follows a redirection, that would carry a token elsewhere, nor asks a proxy.
    async with AsyncExitStack() as stack:
        accounts = await stack.enter_async_context(
            httpx.AsyncClient(
                transport=world.accounts,
                verify=authority,
                limits=limits,
                timeout=5,
                trust_env=False,
            )
        )
        api = await stack.enter_async_context(
            httpx.AsyncClient(
                base_url=settings.api,
                transport=world.api or internal,
                limits=limits,
                timeout=5,
                trust_env=False,
            )
        )
        redis = world.redis or connect(settings)
        stack.push_async_callback(redis.aclose)
        sessions = Sessions(redis, settings.keys_file, world.clock)
        yield Desk(settings, sessions, Provider(settings, accounts), api, world.clock)


def add_sign_in(app: FastAPI, settings: SignInSettings, world: World) -> None:
    app.include_router(router)
    logging.getLogger("uvicorn.access").addFilter(WithoutQuestion())

    @app.middleware("http")
    async def protect(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        for name, value in HEADERS.items():
            response.headers[name] = value
        if settings.secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    @app.exception_handler(NotOurPage)
    async def refused(request: Request, _: NotOurPage) -> Response:
        if request.method == "GET" and not request.url.path.startswith("/api/"):
            return message(request, 403, "Open this from the page of the site.")
        return JSONResponse({"detail": "only our page may ask this"}, 403, PRIVATE)

    @app.exception_handler(Unavailable)
    async def away(request: Request, error: Unavailable) -> Response:
        logger.warning("this needs what does not answer: %s", error)
        if request.url.path.startswith("/api/"):
            return unavailable()
        text = "The sign-in does not answer now. Start again in a few minutes."
        return message(request, 503, text)
