# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The console, and an administrator in front of it."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from html import unescape
from typing import Any

from auth_world import ISSUER, PASSWORD, Browser, World, clients
from fastapi.testclient import TestClient

from vps_auth.applications import Applications
from vps_auth.keyring import Keyring
from vps_auth.main import create
from vps_auth.settings import CONSOLE, console_of

ADDRESS = "https://admin.test"
BOSS = "boss@mail.test"


@dataclass
class Desk:
    """A browser with the pages of the accounts, and the console."""

    world: World
    app: Any
    email: str = BOSS
    address: str = "192.0.2.7"
    accounts: Browser = field(init=False)
    console: TestClient = field(init=False)
    secret: bytes = b""

    def __post_init__(self) -> None:
        self.accounts = self.world.browser(self.address)
        self.console = TestClient(
            self.app,
            base_url=ADDRESS,
            follow_redirects=False,
            headers={"X-Forwarded-For": self.address},
        )

    def sign_in(self) -> None:
        """On the page of the accounts, with the second factor when there is one."""
        answer = self.accounts.submit("/sign-in", email=self.email, password=PASSWORD)
        if self.secret:
            assert answer.headers["location"] == "/second-factor", answer.text
            # A code works once: the next one is for the next half minute.
            self.world.clock.advance(seconds=30)
            code = self.world.code(self.secret)
            answer = self.accounts.submit("/second-factor", code=code)
        assert answer.status_code == 303, answer.text

    def come_back(self, path: str = "/enter") -> Any:
        """Goes to the page of the accounts, and comes back with what it gives."""
        sent = self.console.get(path)
        assert sent.headers["location"].startswith(f"{ISSUER}/authorize?"), sent.text
        given = self.accounts.get(sent.headers["location"].removeprefix(ISSUER))
        assert given.status_code == 303, given.text
        where: str = given.headers["location"]
        assert where.startswith(f"{ADDRESS}/back?"), where
        return self.console.get(where.removeprefix(ADDRESS))

    def enter(self) -> None:
        answer = self.come_back()
        assert answer.headers.get("location") == "/", answer.text

    def get(self, path: str) -> str:
        answer = self.console.get(path)
        assert answer.status_code == 200, (answer.status_code, answer.headers, path)
        return str(answer.text)

    def send(self, path: str, page: str = "/", /, **values: str) -> Any:
        """A form, with the hidden fields that the page has for it."""
        text = self.get(page)
        found = re.search(
            rf'<form method="post" action="{re.escape(path)}".*?</form>', text, re.S
        )
        assert found, text
        hidden = re.findall(
            r'type="hidden" name="([\w.:-]+)" value="([^"]*)"', found[0]
        )
        form = {name: unescape(value) for name, value in hidden}
        assert "csrf" in form, text
        return self.post(path, **{**form, **values})

    def post(self, path: str, origin: str = ADDRESS, /, **values: str) -> Any:
        return self.console.post(path, data=values, headers={"Origin": origin})


def open_console(make_world: Callable[..., World], **changed: Any) -> Desk:
    """An administrator with a second factor, who is not in the console yet."""
    declared = {**clients(), CONSOLE: console_of(ADDRESS, "Test accounts")}
    world = make_world(clients=Applications(declared), console=ADDRESS, **changed)
    app = create(world.service, Keyring(world.service), console=True)
    return new_desk(world, app, options=("--administrator",))


def new_desk(
    world: World, app: Any, email: str = BOSS, options: tuple[str, ...] = ()
) -> Desk:
    world.open_account(email, PASSWORD, *options)
    desk = Desk(world, app, email)
    desk.sign_in()
    desk.secret = world.add_totp(desk.accounts)
    return desk
