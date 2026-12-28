# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""Fixtures of the integration tests: the application of tests/compose.yaml, which runs."""

import json
import shutil
import subprocess
import time
import tomllib
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import sync_playwright

APPLICATION = Path(__file__).resolve().parents[2]
BROWSERS = ("google-chrome", "chromium", "chromium-browser")


class Stack:
    """The running containers, seen from this machine as a visitor sees them."""

    page_url = "http://127.0.0.1:8001"
    api_url = "http://127.0.0.1:8000"
    redis_url = "redis://127.0.0.1:6379/0"
    database_url = "postgresql://vps@127.0.0.1:5432/vps"

    @staticmethod
    def compose(*arguments: str) -> None:
        file = APPLICATION / "tests" / "compose.yaml"
        command = ["docker", "compose", "--file", str(file), *arguments]
        subprocess.run(command, check=True)

    @staticmethod
    def eventually(what: Callable[[], bool], seconds: float = 30) -> bool:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if what():
                return True
            time.sleep(0.5)
        return False

    def answers(self, url: str) -> bool:
        try:
            return httpx.get(url, timeout=2).status_code == 200
        except httpx.TransportError:
            return False

    def status(self) -> dict[str, str]:
        """What the console answers to a guest, in a real browser."""
        path = next(filter(None, map(shutil.which, BROWSERS)), None)
        assert path, f"one of {', '.join(BROWSERS)} is needed"
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=path)
            page = browser.new_page()
            page.goto(self.page_url)
            page.get_by_label("Login").fill("guest")
            page.keyboard.press("Enter")
            page.get_by_label("Command.").fill("systemctl status")
            page.keyboard.press("Enter")
            page.get_by_test_id("api-active").wait_for()
            names = ("api-active", "api-version", "ssr-version", "web-version")
            shown = {name: page.get_by_test_id(name).inner_text() for name in names}
            browser.close()
        return shown


@pytest.fixture(scope="session")
def stack() -> Stack:
    stack = Stack()
    for url in (f"{stack.api_url}/api/health", f"{stack.page_url}/health"):
        ready = stack.eventually(partial(stack.answers, url))
        assert ready, f"{url} does not answer: is `make stack` running?"
    return stack


@pytest.fixture(scope="session")
def versions() -> dict[str, str]:
    """The version that the sources give to each service."""
    versions = {
        name: tomllib.loads((APPLICATION / name / "pyproject.toml").read_text())[
            "project"
        ]["version"]
        for name in ("api", "run", "ssr")
    }
    package = json.loads((APPLICATION / "web" / "package.json").read_text())
    return {**versions, "web": package["version"]}


@pytest.fixture
def without_api(stack: Stack) -> Iterator[None]:
    stack.compose("stop", "api")
    yield
    stack.compose("start", "api")
    assert stack.eventually(partial(stack.answers, f"{stack.api_url}/api/health"))
