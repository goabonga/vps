# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The service on a real PostgreSQL, with a clock and a mailbox that the tests hold."""

import base64
import re
import time
from dataclasses import dataclass, field, replace
from datetime import datetime
from html import unescape
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select

from vps_auth import admin, totp
from vps_auth.mail import MailServer
from vps_auth.models import Account
from vps_auth.protocol.clients import Client, digest
from vps_auth.protocol.pkce import challenge_of
from vps_auth.sending import Sender
from vps_auth.service import Service
from vps_auth.settings import Sizes

DIRECTORY = Path(__file__).resolve().parents[1]
ISSUER = "https://auth.test"
APP, OURS, API = "https://app.test", "https://ours.test", "api"
TOOL = "tool"
SECRETS = {name: f"{name}-" + "s" * 40 for name in ("app", "ours", API)}
ME, PASSWORD = "me@mail.test", "correct horse battery"
VERIFIER = "v" * 43


@dataclass(frozen=True)
class Mailbox(MailServer):
    messages: list[tuple[str, str, str]] = field(default_factory=list)
    pages: list[str] = field(default_factory=list)
    # What each one is called, and when it was written.
    names: list[tuple[str, datetime]] = field(default_factory=list)

    def send(
        self,
        to: str,
        subject: str,
        text: str,
        html: str,
        name: str,
        written: datetime,
    ) -> None:
        self.messages.append((to, subject, text))
        self.pages.append(html)
        self.names.append((name, written))


@dataclass
class Clock:
    moment: float = field(default_factory=time.time)

    def __call__(self) -> float:
        return self.moment

    def advance(self, **parts: float) -> None:
        units = {"seconds": 1, "minutes": 60, "hours": 3600, "days": 86400}
        self.moment += sum(units[name] * value for name, value in parts.items())


def clients() -> dict[str, Client]:
    return {
        "app": Client(
            "app",
            "Some application",
            digest(SECRETS["app"]),
            frozenset({f"{APP}/back"}),
            frozenset({f"{APP}/bye"}),
            f"{APP}/logout",
            (API,),
        ),
        "ours": Client(
            "ours",
            "Ours",
            digest(SECRETS["ours"]),
            frozenset({f"{OURS}/back"}),
            audiences=(API,),
            first_party=True,
            roles=frozenset({"owner"}),
        ),
        # A command line, on the computer of somebody.
        TOOL: Client(TOOL, "The tool", "", frozenset(), audiences=(API,), device=True),
        # It only asks about the tokens that it receives.
        API: Client(
            API,
            "The API",
            digest(SECRETS[API]),
            frozenset(),
            roles=frozenset({"reader", "editor"}),
            personal_tokens=True,
            token_scopes=frozenset({"read", "write"}),
        ),
    }


# The gateway writes it for everybody, the servers of the applications too.
WRITTEN = {"X-Forwarded-For": "203.0.113.50"}


class Browser(TestClient):
    """Somebody's browser: its cookies, and the forms of our pages."""

    world: "World"

    def request(self, *arguments: Any, **options: Any) -> httpx.Response:
        """The emails leave right after the answer."""
        try:
            answer: httpx.Response = super().request(*arguments, **options)
            return answer
        finally:
            if self.world.delivers:
                self.world.deliver()

    def submit(self, path: str, page: str | None = None, **values: str) -> Any:
        """Sends a form, with what the page has for it."""
        found = self.get(page or path)
        hidden = dict(
            re.findall(r'type="hidden" name="(\w+)" value="([^"]*)"', found.text)
        )
        assert "csrf" in hidden, found.text
        form = {name: unescape(value) for name, value in hidden.items()}
        return self.send_form(path, **{**form, **values})

    def send_form(self, path: str, **values: str) -> Any:
        return self.post(path, data=values, headers={"Origin": ISSUER})


@dataclass
class World:
    service: Service
    clock: Clock
    mailbox: Mailbox
    public: Any
    internal: Any
    # Whether the emails leave by themselves.
    delivers: bool = True

    def deliver(self) -> None:
        """Sends what is due, as the threads of the service do."""
        sender = Sender(self.service)
        while sender.turn():
            pass

    def browser(self, address: str = "192.0.2.1") -> Browser:
        return self.browse(self.public, ISSUER, address)

    def browse(self, app: Any, site: str, address: str) -> Browser:
        browser = Browser(
            app,
            base_url=site,
            follow_redirects=False,
            headers={"X-Forwarded-For": address, "User-Agent": "Test browser"},
        )
        browser.world = self
        return browser

    def admin(self, *arguments: str) -> str:
        said = admin.run(self.service, arguments)
        if self.delivers:
            self.deliver()
        return said

    def open_account(
        self, email: str = ME, password: str = PASSWORD, *options: str
    ) -> None:
        link = self.admin("invite", email, *options)
        path = link.removeprefix(ISSUER)
        answer = self.browser("198.51.100.200").submit("/link", path, password=password)
        assert answer.status_code == 200, answer.text

    def account(self, email: str = ME) -> Account:
        with self.service.sessions() as db:
            return db.scalars(select(Account).where(Account.email == email)).one()

    def limit(self, **sizes: int) -> None:
        """Other settings, from now on."""
        settings = replace(self.service.settings, limits=Sizes(**sizes))
        self.service = replace(self.service, settings=settings)
        for app in (self.public, self.internal):
            app.state.service = app.state.kept = self.service

    def signed_in(self, email: str = ME, password: str = PASSWORD) -> Browser:
        browser = self.browser()
        answer = browser.submit("/sign-in", email=email, password=password)
        assert answer.headers["location"] == "/account", answer.text
        return browser

    def last_link(self, to: str) -> str:
        """The path of the last link that this address received."""
        links = [
            found[1]
            for email, _, text in self.mailbox.messages
            if email == to and (found := re.search(r"(/link\?token=\S+)", text))
        ]
        assert links, self.mailbox.messages
        return links[-1]

    def add_address(self, browser: Browser, email: str) -> None:
        browser.submit("/account/addresses", email=email)
        answer = browser.submit("/link", self.last_link(email))
        assert "was added" in answer.text, answer.text

    def add_totp(self, browser: Browser) -> bytes:
        shown = browser.get("/account/authenticator")
        secret = self.read_secret(shown.text)
        csrf = re.search(r'name="csrf" value="(\w+)"', shown.text)
        assert csrf
        answer = browser.send_form(
            "/account/authenticator", csrf=csrf[1], code=self.code(secret)
        )
        assert "recovery codes" in answer.text, answer.text
        self.codes = re.findall(r"<code>([\w-]+)</code>", answer.text)
        return secret

    @staticmethod
    def read_secret(page: str) -> bytes:
        found = re.search(r'class="key">([A-Z2-7]+)<', page)
        assert found, page
        return base64.b32decode(found[1])

    def code(self, secret: bytes) -> str:
        return totp.code(secret, int(self.clock.moment) // 30)

    def call(self, path: str, client: str = "ours", **values: str) -> Any:
        """What the server of an application calls."""
        app = self.internal if path == "/introspect" else self.public
        with TestClient(app, base_url=ISSUER, headers=WRITTEN) as caller:
            if client == TOOL:
                return caller.post(path, data={"client_id": TOOL, **values})
            return caller.post(path, data=values, auth=(client, SECRETS[client]))

    def give_code(self, browser: Browser, client: str = "ours", **more: str) -> str:
        answer = browser.get(authorize(client, **more))
        found = returned(answer)
        assert "code" in found, found
        return found["code"]

    def tokens(self, browser: Browser, client: str = "ours", **more: str) -> Any:
        code = self.give_code(browser, client, **more)
        answer = self.exchange(code, client)
        assert answer.status_code == 200, answer.text
        return answer.json()

    def exchange(self, code: str, client: str = "ours", **changed: str) -> Any:
        values = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": {"ours": OURS, "app": APP}[client] + "/back",
            "code_verifier": VERIFIER,
        }
        values = {k: v for k, v in {**values, **changed}.items() if v}
        return self.call("/token", client, **values)

    def refresh(self, token: str, client: str = "ours", **more: str) -> Any:
        values = {"grant_type": "refresh_token", "refresh_token": token, **more}
        return self.call("/token", client, **values)

    def is_active(self, token: str) -> bool:
        """What our API learns about an access token."""
        answer = self.call("/introspect", API, token=token)
        assert answer.status_code == 200, answer.text
        active: bool = answer.json()["active"]
        return active


def authorize(client: str = "ours", **changed: str) -> str:
    values = {
        "client_id": client,
        "redirect_uri": {"ours": OURS, "app": APP}[client] + "/back",
        "response_type": "code",
        "scope": "openid email roles",
        "state": "the-state",
        "nonce": "the-nonce",
        "code_challenge": challenge_of(VERIFIER),
        "code_challenge_method": "S256",
    }
    return "/authorize?" + urlencode({**values, **changed})


def returned(answer: httpx.Response) -> dict[str, str]:
    """What the browser brings back to the application."""
    assert answer.status_code == 303, answer.text
    return dict(parse_qsl(urlsplit(answer.headers["location"]).query))


def request_in(answer: httpx.Response) -> str:
    """The request that a redirection to one of our pages carries."""
    query = urlsplit(answer.headers["location"]).query
    return parse_qs(query)["request"][0]
