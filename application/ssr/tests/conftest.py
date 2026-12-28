# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Fixtures of the tests of the ssr. For the sign-in: the real accounts, a real PostgreSQL and
a real Redis."""

import base64
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
import redis
from auth_neighbours import migrated_database, open_world, tell_applications
from auth_world import API, ISSUER, SECRETS, Browser, World, clients
from fastapi.testclient import TestClient
from redis.asyncio import Redis

from vps_api.accounts import Accounts
from vps_api.main import create_app as create_api
from vps_auth.protocol.clients import Client, digest
from vps_bdd.engine import create_engine, create_sessions
from vps_ssr.main import Settings, create_app
from vps_ssr.sign_in.routes import World as Outside
from vps_ssr.sign_in.settings import SignInSettings


def write_web_dist(folder: Path) -> Path:
    """A stand-in for the build of the web app: what vite build produces, a
    manifest and its assets."""
    (folder / ".vite").mkdir(parents=True)
    (folder / "assets").mkdir()
    entry = {
        "file": "assets/index-test.js",
        "css": ["assets/index-test.css"],
        "isEntry": True,
        "src": "index.html",
    }
    (folder / ".vite" / "manifest.json").write_text(json.dumps({"index.html": entry}))
    (folder / "assets" / "index-test.js").write_text("console.log('test');\n")
    (folder / "assets" / "index-test.css").write_text("body { margin: 0; }\n")
    return folder


@pytest.fixture
def web_dist(tmp_path: Path) -> Path:
    return write_web_dist(tmp_path / "dist")


def wait_until_ready(url: str, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"the server exited with status {process.returncode}")
        try:
            if httpx.get(f"{url}/health", timeout=1).status_code == 200:
                return
        except httpx.TransportError:
            time.sleep(0.1)
    raise RuntimeError(f"the server did not answer on {url}")


@pytest.fixture(scope="session")
def ssr_url(
    tmp_path_factory: pytest.TempPathFactory, free_port: Callable[[], int]
) -> Iterator[str]:
    """URL of the ssr under test.

    SSR_BASE_URL when it is set (a container, a deployment); otherwise a
    server started on a free port for the session, with the stand-in build.
    """
    url = os.environ.get("SSR_BASE_URL")
    if url:
        yield url.rstrip("/")
        return
    port = free_port()
    command = [sys.executable, "-m", "uvicorn", "vps_ssr.main:app"]
    options = ["--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"]
    web_dist = write_web_dist(tmp_path_factory.mktemp("web") / "dist")
    environment = {**os.environ, "WEB_DIST": str(web_dist), "API_URL": ""}
    process = subprocess.Popen(command + options, env=environment)
    url = f"http://127.0.0.1:{port}"
    try:
        wait_until_ready(url, process)
        yield url
    finally:
        process.terminate()
        process.wait(timeout=10)


@pytest.fixture(scope="session")
def ssr(ssr_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=ssr_url, timeout=5) as client:
        yield client


COMPOSE = Path(__file__).resolve().parents[2] / "compose.yaml"
SITE = "https://site.test"
# The script of our page, as the browser says it.
PAGE = {"Sec-Fetch-Site": "same-origin", "X-Vps-Page": "1"}


@contextmanager
def redis_server(directory: Path, *options: str) -> Iterator[None]:
    """The program of this machine, or a container of the image that compose.yaml names."""
    arguments = ["redis-server", "--save", "", *options]
    if shutil.which("redis-server"):
        process = subprocess.Popen(
            arguments, cwd=directory, stdout=subprocess.DEVNULL, text=True
        )
        try:
            yield
        finally:
            process.terminate()
            process.wait(timeout=20)
        return
    image = re.search(r"image: (\S*redis:\S+)", COMPOSE.read_text())
    assert image
    command = ["docker", "run", "--detach", "--network=host"]
    command += [f"--user={os.getuid()}", f"--volume={directory}:{directory}:ro"]
    started = subprocess.run(
        [*command, image[1], *arguments], capture_output=True, text=True, check=True
    )
    try:
        yield
    finally:
        remove = ["docker", "rm", "--force", started.stdout.strip()]
        subprocess.run(remove, capture_output=True, check=True)


def wait_for(client: redis.Redis) -> None:
    deadline = time.monotonic() + 20
    while True:
        try:
            client.ping()
            return
        except redis.ConnectionError:
            assert time.monotonic() < deadline, "redis did not start"
            time.sleep(0.1)


@pytest.fixture(scope="session")
def redis_url(
    tmp_path_factory: pytest.TempPathFactory, free_port: Callable[[], int]
) -> Iterator[str]:
    port = free_port()
    with redis_server(tmp_path_factory.mktemp("redis"), "--port", str(port)):
        wait_for(redis.Redis(port=port))
        yield f"redis://127.0.0.1:{port}/0"


@pytest.fixture
def store(redis_url: str) -> redis.Redis:
    """What somebody who holds Redis sees."""
    client = redis.Redis.from_url(redis_url)
    client.flushall()
    return client


@pytest.fixture(scope="session")
def auth_migrated(postgresql: Any) -> str:
    return migrated_database(postgresql)


@pytest.fixture
def world(postgresql: Any, auth_migrated: str) -> Iterator[World]:
    known = {
        "vps-ssr": Client(
            "vps-ssr",
            "The site",
            digest(SECRETS["ours"]),
            frozenset({f"{SITE}/sign-in/back"}),
            frozenset({f"{SITE}/"}),
            f"{SITE}/sign-in/ended",
            (API,),
            first_party=True,
            authorization_challenge=True,
            sign_up_uri=f"{SITE}/",
        ),
        API: clients()[API],
    }
    with open_world(postgresql.create(template=auth_migrated), known) as world:
        yield world


@dataclass
class Recorder(httpx.AsyncBaseTransport):
    """What goes out of the ssr: it may be cut, and the tests read it."""

    inside: httpx.AsyncBaseTransport
    requests: list[httpx.Request] = field(default_factory=list)
    # What answers instead.
    instead: Callable[[httpx.Request], httpx.Response] | None = None

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.instead:
            return self.instead(request)
        return await self.inside.handle_async_request(request)

    def paths(self) -> list[str]:
        return [request.url.path for request in self.requests]


class Proxy(httpx.ASGITransport):
    """What is in front of the accounts: it writes who calls."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        request.headers["X-Forwarded-For"] = "192.0.2.80"
        return await super().handle_async_request(request)


@dataclass
class Site:
    """The ssr, and what it calls."""

    world: World
    store: redis.Redis
    settings: SignInSettings
    app: Any
    accounts: Recorder
    api: Recorder
    # What started the ssr: its loop has the connections.
    started: TestClient

    def browser(self) -> TestClient:
        """Somebody's, on our page."""
        client = TestClient(self.app, base_url=SITE, follow_redirects=False)
        client.portal = self.started.portal
        return client

    def begin(self, browser: TestClient, back: str = "/") -> str:
        """The address of the accounts that the browser is sent to."""
        answer = browser.get(
            "/sign-in", params={"back": back}, headers={"Sec-Fetch-Site": "same-origin"}
        )
        assert answer.status_code == 303, answer.text
        return str(answer.headers["location"])

    def authorize(self, address: str, person: Browser | None = None) -> str:
        """The accounts, with somebody who signed in there: where they send the browser."""
        parts = urlsplit(address)
        assert f"{parts.scheme}://{parts.netloc}" == ISSUER
        person = person or self.world.signed_in()
        answer = person.get(f"{parts.path}?{parts.query}")
        assert answer.status_code == 303, answer.text
        return str(answer.headers["location"])

    def sign_in(self, person: Browser | None = None, back: str = "/") -> TestClient:
        browser = self.browser()
        address = self.authorize(self.begin(browser, back), person)
        answer = browser.get(address, headers={"Sec-Fetch-Site": "cross-site"})
        assert (answer.status_code, answer.headers.get("location")) == (303, back)
        return browser

    @staticmethod
    def me(browser: TestClient, **headers: str) -> httpx.Response:
        found: httpx.Response = browser.get("/api/me", headers={**PAGE, **headers})
        return found

    @staticmethod
    def sign_out(browser: TestClient, **headers: str) -> httpx.Response:
        values = {**PAGE, "Origin": SITE, **headers}
        found: httpx.Response = browser.post("/sign-out", headers=values)
        return found

    def tell(self) -> int:
        """The accounts send the notices that wait."""
        return tell_applications(self.world, self.browser())


@pytest.fixture
def site(
    world: World, store: redis.Redis, redis_url: str, web_dist: Path, tmp_path: Path
) -> Iterator[Site]:
    secret, keys, of_api = (tmp_path / name for name in ("secret", "keys", "api"))
    secret.write_text(SECRETS["ours"])
    of_api.write_text(SECRETS[API])
    keys.write_text(base64.b64encode(secrets.token_bytes(32)).decode() + "\n")
    sessions = create_sessions(
        create_engine({"DATABASE_URL": "postgresql://vps@127.0.0.1:1/vps"})
    )
    internal = httpx.ASGITransport(world.internal)
    asked = Accounts("https://internal.test", API, of_api, None, internal)
    settings = SignInSettings(
        issuer=ISSUER,
        address=SITE,
        api="https://api.test",
        sessions=redis_url,
        secret_file=secret,
        keys_file=keys,
        sign_up=True,
        on_page=True,
        address_header="X-Forwarded-For",
    )
    api = create_api([], sessions, asked)
    # Its own start is not run: this is what it does.
    api.state.accounts, api.state.accounts_client = asked, asked.open()
    accounts = Recorder(Proxy(world.public))
    to_api = Recorder(httpx.ASGITransport(api))
    outside = Outside(accounts, to_api, Redis.from_url(redis_url), world.clock)
    app = create_app(Settings(web_dist, "", settings), outside)
    with TestClient(app, base_url=SITE) as started:
        yield Site(world, store, settings, app, accounts, to_api, started)
