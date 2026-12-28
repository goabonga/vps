# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The service as it runs, from the sources or in the image AUTH_IMAGE, in a real browser."""

import base64
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Any

import httpx
import pytest
import uvicorn
from auth_example import Page, make_api
from auth_world import ME, PASSWORD
from fastapi import FastAPI
from playwright.sync_api import Browser, expect, sync_playwright
from playwright.sync_api import Page as Tab
from sqlalchemy import func, select, text

from vps_auth import totp
from vps_auth.console.access import LOCK
from vps_auth.protocol.clients import DEVICE_GRANT
from vps_bdd.engine import create_engine

# They run the image, when there is one.
pytestmark = pytest.mark.image

BROWSERS = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")


@dataclass
class Running:
    """The provider and the application that uses it."""

    address: str
    internal: str
    page: str
    api: str
    console: str
    command: list[str]
    environment: dict[str, str]
    process: subprocess.Popen[bytes]

    def admin(self, *arguments: str) -> str:
        done = subprocess.run(
            [*self.command, "vps_auth.admin", *arguments],
            env=self.environment,
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout.strip()

    def restart(self) -> None:
        self.process.terminate()
        self.process.wait(timeout=30)
        self.process = start(self)


def start(running: Running) -> subprocess.Popen[bytes]:
    process = subprocess.Popen(
        [*running.command, "vps_auth.main"], env=running.environment
    )
    wait(f"{running.internal}/ready", process)
    return process


def serve(app: FastAPI, port: int) -> uvicorn.Server:
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True).start()
    deadline = time.monotonic() + 30
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    assert server.started
    return server


def wait(url: str, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"the service exited with status {process.returncode}")
        try:
            if httpx.get(url, timeout=1).status_code == 200:
                return
        except httpx.TransportError:
            time.sleep(0.1)
    raise RuntimeError(f"the service did not answer on {url}")


@pytest.fixture
def running(
    request: pytest.FixtureRequest,
    auth_database_url: str,
    free_port: Callable[[], int],
    tmp_path: Path,
) -> Iterator[Running]:
    port, internal, page_port, api_port, console_port = (free_port() for _ in range(5))
    console = f"http://localhost:{console_port}"
    issuer, page = f"http://localhost:{port}", f"http://localhost:{page_port}"
    given = {name: secrets.token_urlsafe(32) for name in ("page", "api")}
    (tmp_path / "clients").mkdir()
    for name, secret in given.items():
        (tmp_path / "clients" / name).write_text(secret)
    key = base64.b64encode(secrets.token_bytes(32)).decode()
    (tmp_path / "keys").write_text(key)
    declared: list[dict[str, Any]] = [
        {
            "id": "page",
            "name": "Example",
            "redirect_uris": [f"{page}/back"],
            "post_logout_redirect_uris": [f"{page}/"],
            "backchannel_logout_uri": f"{page}/logout",
            "audiences": ["api"],
        },
        {
            "id": "api",
            "name": "The API",
            "roles": ["editor"],
            "personal_tokens": True,
            "token_scopes": ["read", "write"],
        },
        {"id": "tool", "name": "The tool", "device": True, "audiences": ["api"]},
    ]
    settings = {"product_name": "Accounts", "clients": declared}
    (tmp_path / "settings.json").write_text(json.dumps(settings))
    variables = {
        "DATABASE_URL": auth_database_url,
        "AUTH_ISSUER": issuer,
        "AUTH_PORT": str(port),
        "AUTH_INTERNAL_PORT": str(internal),
        "AUTH_CONSOLE_PORT": str(console_port),
        "AUTH_CONSOLE_ADDRESS": console,
        "AUTH_ENCRYPTION_KEYS_FILE": str(tmp_path / "keys"),
        "AUTH_SETTINGS": str(tmp_path / "settings.json"),
        "AUTH_CLIENT_SECRETS": str(tmp_path / "clients"),
        # Nobody is in front, but for the test that says so.
        **getattr(request, "param", {}),
    }
    command = [sys.executable, "-m"]
    if image := os.environ.get("AUTH_IMAGE"):
        command = [
            *("docker", "run", "--rm", "--network=host", "--read-only"),
            *("--cap-drop=ALL", f"--user={os.getuid()}:{os.getgid()}"),
            f"--volume={tmp_path}:{tmp_path}:ro",
            *(f"--env={name}={value}" for name, value in variables.items()),
            image,
        ]
    environment = {**os.environ, **variables}
    process = subprocess.Popen([*command, "vps_auth.main"], env=environment)
    api = f"http://127.0.0.1:{api_port}"
    example = Page(page, issuer, api, "page", given["page"])
    introspection = f"http://127.0.0.1:{internal}/introspect"
    servers: list[uvicorn.Server] = []
    try:
        servers.append(serve(example.make(), page_port))
        protected = make_api(introspection, "api", given["api"])
        servers.append(serve(protected, api_port))
        wait(f"http://127.0.0.1:{internal}/ready", process)
        running = Running(
            issuer,
            f"http://127.0.0.1:{internal}",
            page,
            api,
            console,
            command,
            environment,
            process,
        )
        yield running
        process = running.process
    finally:
        for server in servers:
            server.should_exit = True
        process.terminate()
        process.wait(timeout=30)


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    path = os.environ.get("BROWSER") or next(
        filter(None, map(shutil.which, BROWSERS)), ""
    )
    if not path:
        if os.environ.get("CI"):
            pytest.fail("no browser")
        pytest.skip("no browser on this machine")
    with sync_playwright() as playwright:
        found = playwright.chromium.launch(executable_path=path)
        yield found
        found.close()


@pytest.fixture
def tab(browser: Browser) -> Iterator[Tab]:
    context = browser.new_context()
    context.set_default_timeout(15000)
    opened = context.new_page()
    problems: list[str] = []
    opened.on("pageerror", lambda error: problems.append(str(error)))
    opened.on(
        "console",
        lambda message: (
            problems.append(message.text)
            if "Content Security Policy" in message.text
            else None
        ),
    )
    yield opened
    context.close()
    assert problems == []


def open_account(running: Running, tab: Tab) -> None:
    tab.goto(running.admin("invite", ME))
    tab.get_by_label("Password").fill(PASSWORD)
    tab.get_by_role("button", name="Continue").click()
    expect(
        tab.get_by_role("heading", name="Your account is open", exact=True)
    ).to_be_visible()


def sign_in(tab: Tab) -> None:
    tab.get_by_label("Email address").fill(ME)
    tab.get_by_label("Password").fill(PASSWORD)
    tab.get_by_role("button", name="Sign in", exact=True).click()


def type_code(tab: Tab, secret: bytes, button: str) -> None:
    tab.get_by_label("Code").fill(totp.code(secret, int(time.time()) // 30))
    tab.get_by_role("button", name=button).click()


def ask_api(running: Running, token: str, method: str = "GET") -> httpx.Response:
    path = "/me" if method == "GET" else "/links"
    headers = {"Authorization": f"Bearer {token}"}
    return httpx.request(method, running.api + path, headers=headers)


def test_somebody_uses_an_application(running: Running, tab: Tab) -> None:
    """From the page of the application to its API and back, then signed out of both."""
    open_account(running, tab)
    tab.goto(running.page)
    tab.get_by_role("link", name="Sign in").click()
    expect(tab.get_by_text("to continue to Example")).to_be_visible()
    sign_in(tab)
    tab.get_by_role("button", name="Accept").click()
    expect(tab.locator("#email")).to_have_text(ME)
    expect(tab.locator("#api")).to_have_text("200")
    # The browser of the user has no token, not even in a place that scripts read.
    kept = tab.context.cookies(running.page)
    assert {
        cookie["name"] for cookie in kept if cookie["value"].count(".") == 2
    } == set()

    tab.get_by_role("link", name="Sign out").click()
    expect(tab.get_by_role("link", name="Sign in")).to_be_visible()
    tab.goto(f"{running.address}/account")
    expect(tab.get_by_role("heading", name="Sign in", exact=True)).to_be_visible()


def test_a_sign_out_counts_at_once_everywhere(running: Running, tab: Tab) -> None:
    open_account(running, tab)
    tab.goto(f"{running.page}/enter")
    sign_in(tab)
    tab.get_by_role("button", name="Accept").click()
    expect(tab.locator("#api")).to_have_text("200")

    running.admin("sign-out", ME)
    tab.goto(running.page)
    # The API refuses now; the page is told a few seconds later.
    if tab.locator("#api").count():
        expect(tab.locator("#api")).to_have_text("401")
    deadline = time.monotonic() + 20
    while tab.locator("#email").count() and time.monotonic() < deadline:
        time.sleep(0.5)
        tab.reload()
    expect(tab.get_by_role("link", name="Sign in")).to_be_visible()


def test_without_the_provider_the_api_refuses(running: Running, tab: Tab) -> None:
    open_account(running, tab)
    tab.goto(f"{running.page}/enter")
    sign_in(tab)
    tab.get_by_role("button", name="Accept").click()
    expect(tab.locator("#api")).to_have_text("200")
    running.process.terminate()
    running.process.wait(timeout=30)
    tab.reload()
    expect(tab.locator("#api")).to_have_text("503")


@pytest.mark.parametrize(
    "running", [{}, {"AUTH_ADDRESS_HEADER": "X-Forwarded-For"}], indirect=True
)
def test_a_passkey_and_an_authenticator(running: Running, tab: Tab) -> None:
    """With the authenticator that the browser simulates, also as it is behind the gateway."""
    tab.context.set_extra_http_headers({"X-Forwarded-For": "192.0.2.1"})
    open_account(running, tab)
    tools = tab.context.new_cdp_session(tab)
    tools.send("WebAuthn.enable")
    options = {
        "protocol": "ctap2",
        "transport": "internal",
        "hasResidentKey": True,
        "hasUserVerification": True,
        "isUserVerified": True,
        "automaticPresenceSimulation": True,
    }
    tools.send("WebAuthn.addVirtualAuthenticator", {"options": options})
    tab.goto(f"{running.address}/sign-in")
    sign_in(tab)
    tab.get_by_label("Name of the new passkey").fill("My phone")
    tab.get_by_role("button", name="Add a passkey").click()
    expect(
        tab.get_by_role("heading", name="Keep your recovery codes", exact=True)
    ).to_be_visible()
    tab.get_by_role("link", name="I kept them").click()
    expect(tab.get_by_text("My phone")).to_be_visible()

    tab.get_by_role("link", name="Add an authenticator application").click()
    expect(tab.get_by_role("img")).to_be_visible()
    key = tab.locator(".key").inner_text()
    type_code(tab, base64.b32decode(key), "Add")
    expect(tab.get_by_text("Added", exact=True)).to_be_visible()

    tab.get_by_role("button", name="Sign out").click()
    expect(
        tab.get_by_role("heading", name="You are signed out", exact=True)
    ).to_be_visible()
    tab.goto(f"{running.address}/sign-in")
    tab.get_by_role("button", name="Sign in with a passkey").click()
    expect(tab.get_by_role("heading", name="Your account")).to_be_visible()
    tab.goto(f"{running.address}/sign-in")
    sign_in(tab)
    expect(tab.get_by_role("heading", name="One more step", exact=True)).to_be_visible()
    tab.get_by_role("button", name="Use a passkey").click()
    expect(tab.get_by_role("heading", name="Your account")).to_be_visible()


def enter_console(running: Running, tab: Tab) -> None:
    tab.goto(running.admin("invite", ME, "--administrator"))
    tab.get_by_label("Password").fill(PASSWORD)
    tab.get_by_role("button", name="Continue").click()
    # Without a second factor, the provider asks for one, then goes on.
    tab.goto(running.console)
    sign_in(tab)
    tab.get_by_role("link", name="Add an authenticator").click()
    key = base64.b32decode(tab.locator(".key").inner_text())
    type_code(tab, key, "Add")
    expect(tab.get_by_role("heading", name="Keep your recovery codes")).to_be_visible()
    tab.goto(running.console)
    expect(
        tab.get_by_role("heading", name="Administration", exact=True)
    ).to_be_visible()


def test_the_console_does_not_delay_the_applications(
    running: Running, tab: Tab
) -> None:
    """Many changes that wait for the same lock hold no connection of the internal port."""
    enter_console(running, tab)
    tab.goto(f"{running.page}/enter")
    tab.get_by_role("button", name="Accept").click()
    expect(tab.locator("#api")).to_have_text("200")
    tab.goto(f"{running.console}/groups")
    csrf = tab.locator('input[name="csrf"]').first.get_attribute("value")
    cookies = tab.context.cookies(running.console)
    headers = {
        "Origin": running.console,
        "Cookie": "; ".join(f"{one['name']}={one['value']}" for one in cookies),
    }

    def change(number: int) -> int:
        form = {"csrf": csrf, "name": f"group-{number}"}
        url = f"{running.console}/groups"
        return httpx.post(url, data=form, headers=headers, timeout=60).status_code

    engine = create_engine({"DATABASE_URL": running.environment["DATABASE_URL"]})
    waiting = text(
        "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted"
    )
    with ThreadPoolExecutor(4) as pool, engine.connect() as held:
        held.execute(select(func.pg_advisory_xact_lock(LOCK)))
        changes = [pool.submit(change, number) for number in range(4)]
        deadline = time.monotonic() + 10
        while not held.scalar(waiting):
            assert time.monotonic() < deadline
        time.sleep(1)
        # The API asks about the token, and refuses after two seconds without an answer.
        tab.goto(running.page)
        found = tab.locator("#api").inner_text()
        ready = httpx.get(f"{running.internal}/ready", timeout=30).status_code
        held.rollback()
        assert 303 in [one.result() for one in changes]
    engine.dispose()
    assert (found, ready) == ("200", 200)


def test_an_administrator_adds_an_application(
    running: Running, tab: Tab, free_port: Callable[[], int]
) -> None:
    """In the console, that signs them in like any application; then somebody uses it."""
    enter_console(running, tab)
    tab.get_by_role("link", name="Applications", exact=True).click()
    tab.get_by_role("link", name="Add an application").click()
    tab.get_by_role("link", name="A web application").click()
    port = free_port()
    address = f"http://localhost:{port}"
    tab.get_by_label("Identifier").fill("second")
    tab.get_by_label("Name", exact=True).fill("The second one")
    tab.get_by_label("Where people come back").fill(f"{address}/back")
    tab.get_by_label("The API").check()
    tab.get_by_role("button", name="Add it").click()
    secret = tab.locator(".key").inner_text()

    second = Page(address, running.address, running.api, "second", secret)
    server = serve(second.make(), port)
    try:
        tab.goto(f"{address}/enter")
        expect(tab.get_by_text("The second one will know")).to_be_visible()
        tab.get_by_role("button", name="Accept").click()
        expect(tab.locator("#api")).to_have_text("200")
        tab.goto(f"{running.console}/applications/second")
        tab.get_by_role("button", name="Disable it").click()
        tab.get_by_role("button", name="Yes, do it").click()
        expect(tab.get_by_text("Disabled since")).to_be_visible()
        tab.goto(address)
        expect(tab.locator("#api")).to_have_text("401")
    finally:
        server.should_exit = True


def test_the_probes_and_the_measures(running: Running) -> None:
    for path in ("/health", "/ready"):
        assert httpx.get(running.internal + path).json() == {"status": "ok"}
    assert "vps_auth_events" in httpx.get(f"{running.internal}/metrics").text
    assert httpx.get(f"{running.address}/metrics").status_code == 404


def test_the_service_stops_when_it_is_asked(running: Running) -> None:
    before = time.monotonic()
    running.process.terminate()
    running.process.wait(timeout=30)
    assert time.monotonic() - before < 15


@pytest.mark.parametrize(
    "running", [{"AUTH_ADDRESS_HEADER": "X-Forwarded-For"}], indirect=True
)
def test_many_sign_ins_do_not_delay_the_applications(running: Running) -> None:
    """The passwords take the time and the threads of the public port only."""
    with httpx.Client(base_url=running.address) as client:
        shown = client.get("/sign-in", headers={"X-Forwarded-For": "192.0.2.1"})
    visit = shown.headers["set-cookie"].partition(";")[0]
    csrf = re.findall(r'name="csrf" value="(\w+)"', shown.text)[0]
    headers = {"Origin": running.address, "Cookie": visit}

    def guess(number: int) -> int:
        form = {"csrf": csrf, "email": f"a{number}@mail.test", "password": "wrong"}
        answer = httpx.post(
            f"{running.address}/sign-in",
            data=form,
            headers={**headers, "X-Forwarded-For": f"192.0.2.{number}"},
            timeout=60,
        )
        return answer.status_code

    secret = Path(running.environment["AUTH_CLIENT_SECRETS"], "api").read_text()
    with ThreadPoolExecutor(150) as pool:
        tries = [pool.submit(guess, number) for number in range(150)]
        times = []
        while not all(one.done() for one in tries):
            before = time.monotonic()
            answer = httpx.post(
                f"{running.internal}/introspect",
                data={"token": "unknown"},
                auth=("api", secret),
                timeout=30,
            )
            assert answer.json() == {"active": False}
            times.append(time.monotonic() - before)
    assert median(times) < 1


def test_a_token_for_a_program(running: Running, tab: Tab) -> None:
    """Made on the page, used on the API, and removed."""
    open_account(running, tab)
    for arguments in (
        ("create", "writers"),
        ("give", "writers", "api", "editor"),
        ("add", "writers", ME),
    ):
        running.admin("group", *arguments)
    tab.goto(f"{running.address}/sign-in")
    sign_in(tab)
    tab.get_by_role("link", name="Make a token").click()
    tab.get_by_label("Name").fill("backup")
    tab.get_by_label("your role editor").check()
    tab.get_by_role("button", name="Make the token").click()
    expect(tab.get_by_role("heading", name="Copy your token")).to_be_visible()
    token = tab.locator(".key").inner_text()

    answer = ask_api(running, token)
    assert (answer.status_code, answer.json()["roles"]) == (200, ["editor"])
    assert ask_api(running, token, "DELETE").status_code == 200
    running.admin("group", "remove", "writers", ME)
    assert ask_api(running, token, "DELETE").status_code == 403

    tab.get_by_role("link", name="I kept it").click()
    expect(tab.get_by_text("last used")).to_be_visible()
    tab.get_by_role("button", name="Remove the token backup").click()
    expect(tab.get_by_text("backup")).to_have_count(0)
    assert ask_api(running, token).status_code == 401


def test_a_program_without_a_browser(running: Running, tab: Tab) -> None:
    """The person signs in on the way, reads who asks, accepts, and ends it later."""
    open_account(running, tab)
    asked = httpx.post(
        f"{running.address}/device_authorization",
        data={"client_id": "tool", "scope": "openid roles"},
    ).json()

    def poll() -> dict[str, Any]:
        form = {
            "client_id": "tool",
            "grant_type": DEVICE_GRANT,
            "device_code": asked["device_code"],
        }
        found: dict[str, Any] = httpx.post(f"{running.address}/token", data=form).json()
        return found

    assert poll()["error"] == "authorization_pending"
    tab.goto(asked["verification_uri_complete"])
    sign_in(tab)
    expect(tab.get_by_label("Code")).to_have_value(asked["user_code"])
    tab.get_by_role("button", name="Continue").click()
    expect(tab.get_by_role("heading", name="Did you start The tool?")).to_be_visible()
    expect(tab.get_by_text("Refuse if you did not start it")).to_be_visible()
    time.sleep(asked["interval"])
    assert poll()["error"] == "authorization_pending"
    tab.get_by_role("button", name="I started it: accept").click()
    expect(tab.get_by_role("heading", name="Your device is connected")).to_be_visible()
    time.sleep(asked["interval"])
    token = poll()["access_token"]
    assert ask_api(running, token).status_code == 200

    tab.get_by_role("link", name="your account").click()
    expect(tab.get_by_text("Device, ")).to_be_visible()
    tab.get_by_role("button", name="End every other session").click()
    expect(tab.get_by_text("Device, ")).to_have_count(0)
    assert ask_api(running, token).status_code == 401


def test_a_factor_that_is_required(running: Running, tab: Tab) -> None:
    """Somebody without one is led to add it, and then comes to the application."""
    settings = Path(running.environment["AUTH_SETTINGS"])
    declared = json.loads(settings.read_text())
    declared["second_factor"] = True
    settings.write_text(json.dumps(declared))
    running.restart()
    open_account(running, tab)
    tab.goto(f"{running.page}/enter")
    sign_in(tab)
    tab.get_by_role("link", name="Add an authenticator").click()
    secret = base64.b32decode(tab.locator(".key").inner_text())
    type_code(tab, secret, "Add")
    tab.get_by_role("link", name="I kept them").click()
    tab.get_by_role("button", name="Accept").click()
    expect(tab.locator("#api")).to_have_text("200")

    # The next time, a password alone does not enter.
    tab.context.clear_cookies()
    tab.goto(f"{running.page}/enter")
    sign_in(tab)
    expect(tab.get_by_role("heading", name="One more step", exact=True)).to_be_visible()
    expect(tab.locator("#api")).to_have_count(0)
