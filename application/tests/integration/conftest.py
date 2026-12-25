# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""Fixtures of the integration tests: the application of tests/compose.yaml, which runs."""

import json
import os
import shutil
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path

import httpx
import pytest

APPLICATION = Path(__file__).resolve().parents[2]
BROWSERS = ("google-chrome", "chromium", "chromium-browser")

# Run where the api writes its emails: the container has no shell.
EMAILS = """
import email, email.policy, pathlib, sys
for path in sorted(pathlib.Path(sys.argv[1]).glob("*.eml")):
    message = email.message_from_bytes(path.read_bytes(), policy=email.policy.default)
    if message["To"] == sys.argv[2]:
        print(message.get_body(("plain",)).get_content())
"""
# The MAIL_DIRECTORY of tests/compose.yaml.
MAIL = "/tmp/mail"  # noqa: S108 - in the container, which has its own


class Stack:
    """The running containers, seen from this machine as a visitor sees them."""

    page_url = os.environ.get("PAGE_URL", "http://127.0.0.1:8001")
    api_url = os.environ.get("API_URL", "http://127.0.0.1:8000")
    browsers = BROWSERS
    redis_url = "redis://127.0.0.1:6379/0"
    database_url = "postgresql://vps@127.0.0.1:5432/vps"

    @staticmethod
    def compose(*arguments: str) -> None:
        file = APPLICATION / "tests" / "compose.yaml"
        command = ["docker", "compose", "--file", str(file), *arguments]
        subprocess.run(command, check=True)

    def emails(self, address: str) -> str:
        """The texts of the emails that an address received, from the first to the last."""
        if directory := os.environ.get("MAIL_DIRECTORY"):
            command = [sys.executable, "-c", EMAILS, directory, address]
        else:
            file = APPLICATION / "tests" / "compose.yaml"
            command = ["docker", "compose", "--file", str(file), "exec", "--no-TTY"]
            command += ["api", "python3", "-c", EMAILS, MAIL, address]
        done = subprocess.run(command, check=True, capture_output=True, text=True)
        return done.stdout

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

    def shown(self, tmp_path: Path) -> str:
        """The page once its script ran, in a real browser."""
        browser = next(filter(None, map(shutil.which, BROWSERS)), None)
        assert browser, f"one of {', '.join(BROWSERS)} is needed"
        options = ["--headless", "--disable-gpu", f"--user-data-dir={tmp_path}"]
        # The time that the page has to call the api, in its own clock.
        options += ["--virtual-time-budget=10000", "--dump-dom"]
        command = [browser, *options, self.page_url]
        done = subprocess.run(command, capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr
        return done.stdout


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
