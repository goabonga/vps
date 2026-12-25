# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Fixtures of the functional tests of the api: a server, or Chevetre in process.

Chevetre has a real PostgreSQL, a catalogue in a directory, and a publisher.
"""

import base64
import email.policy
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from email import message_from_bytes
from email.message import EmailMessage
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from vps_api.chevetre.package import build
from vps_api.chevetre.settings import Settings, Stripe
from vps_api.chevetre.signature import sign
from vps_api.main import create_app
from vps_bdd.engine import create_engine, create_sessions


def wait_until_ready(url: str, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"the server exited with status {process.returncode}")
        try:
            if httpx.get(f"{url}/api/health", timeout=1).status_code == 200:
                return
        except httpx.TransportError:
            time.sleep(0.1)
    raise RuntimeError(f"the server did not answer on {url}")


@pytest.fixture(scope="session")
def api_url(free_port: Callable[[], int]) -> Iterator[str]:
    """URL of the api under test.

    API_BASE_URL when it is set (a container, a deployment); otherwise a
    server started on a free port for the session.
    """
    url = os.environ.get("API_BASE_URL")
    if url:
        yield url.rstrip("/")
        return
    port = free_port()
    command = [sys.executable, "-m", "uvicorn", "vps_api.main:app"]
    options = ["--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"]
    process = subprocess.Popen(command + options)
    url = f"http://127.0.0.1:{port}"
    try:
        wait_until_ready(url, process)
        yield url
    finally:
        process.terminate()
        process.wait(timeout=10)


@pytest.fixture(scope="session")
def api(api_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=api_url, timeout=5) as client:
        yield client


PAGE = "https://shop.example"
API = "https://api.shop.example"
# What the browser and the script of the page add to a request.
FROM_THE_PAGE = {"Origin": PAGE, "X-Chevetre": "1"}

DESCRIPTION = """
slug = "{slug}"
version = "{version}"
title = "{title}"
summary = "A server, and nothing else."
license = "MIT"
free = {free}
contents = ["a playbook"]
requirements = ["Ansible 2.18"]
docs = ["docs/first-steps.md"]
"""


class Publisher:
    """Makes and signs packages, and sends them."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.key = directory / "key"
        command = ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "tests"]
        subprocess.run([*command, "-f", str(self.key)], check=True)
        self.public_key = self.key.with_suffix(".pub").read_text().strip()

    def package(
        self,
        version: str,
        slug: str = "paid-server",
        title: str = "The server",
        free: bool = False,
        note: str = "",
    ) -> Path:
        source = self.directory / f"{slug}-{version}-source"
        (source / "docs").mkdir(parents=True, exist_ok=True)
        said = DESCRIPTION.format(
            slug=slug, version=version, title=title, free=str(free).lower()
        )
        (source / "solution.toml").write_text(said)
        changes = f"# Changelog\n\n## {version}\n\n- What {version} changes. {note}\n"
        (source / "CHANGELOG.md").write_text(changes)
        (source / "docs/first-steps.md").write_text(
            f"# First steps\n\nVersion {version}."
        )
        return build(source, self.directory)

    def headers(self, package: Path) -> dict[str, str]:
        signature = sign(package, self.key).read_bytes()
        return {
            "Chevetre-Sha512": hashlib.sha512(package.read_bytes()).hexdigest(),
            "Chevetre-Signature": base64.b64encode(signature).decode(),
        }

    def send(self, client: httpx.Client, package: Path) -> httpx.Response:
        return client.put(
            "/api/chevetre/packages",
            content=package.read_bytes(),
            headers=self.headers(package),
        )


@pytest.fixture
def publisher(tmp_path: Path) -> Publisher:
    return Publisher(tmp_path)


@pytest.fixture
def engine(database_url: str) -> Iterator[Engine]:
    engine = create_engine({"DATABASE_URL": database_url})
    yield engine
    engine.dispose()


@pytest.fixture
def sessions(engine: Engine) -> sessionmaker[Session]:
    return create_sessions(engine)


@pytest.fixture
def settings(tmp_path: Path, publisher: Publisher) -> Settings:
    return Settings(
        page_url=PAGE,
        catalogue=tmp_path / "catalogue",
        signers=(publisher.public_key,),
        mail_directory=tmp_path / "mail",
    )


def load_double() -> ModuleType:
    """The double of Stripe, which is not part of a package."""
    path = Path(__file__).resolve().parents[2] / "tests/integration/stripe_double.py"
    spec = importlib.util.spec_from_file_location("stripe_double", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Till:
    """The double of Stripe on a port of this machine, and the webhooks that it signs.

    The library of Stripe calls it over HTTP. Its events wait for the test, which delivers them
    when it wants, in the order that it wants.
    """

    def __init__(self, port: int) -> None:
        self.module = load_double()
        self.url = f"http://127.0.0.1:{port}"
        self.double = self.module.Double(self.url)
        config = uvicorn.Config(
            self.module.create_app(self.double), port=port, log_level="error"
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        while not self.server.started:
            assert self.thread.is_alive()
            time.sleep(0.01)

    def close(self) -> None:
        self.server.should_exit = True
        self.thread.join(10)

    @property
    def settings(self) -> Stripe:
        return Stripe(
            secret_key=self.module.SECRET_KEY,
            webhook_secrets=(self.module.WEBHOOK_SECRET,),
            price_month="price_month",
            price_year="price_year",
            api_url=self.url,
        )

    def deliver(self, client: TestClient, event: Any, **options: Any) -> httpx.Response:
        body = json.dumps(event).encode()
        headers = {"Stripe-Signature": self.module.signature(body, **options)}
        answer: httpx.Response = client.post(
            "/api/chevetre/stripe", content=body, headers=headers
        )
        return answer

    def deliver_all(self, client: TestClient) -> None:
        """Every event that waits, in their order."""
        while self.double.events:
            answer = self.deliver(client, self.double.events.pop(0))
            assert answer.status_code == 200, answer.text


@pytest.fixture
def till(free_port: Callable[[], int]) -> Iterator[Till]:
    till = Till(free_port())
    yield till
    till.close()


def plain(message: EmailMessage) -> str:
    """The text of an email, beside its HTML."""
    part = message.get_body(("plain",))
    assert part
    text: str = part.get_content()
    return text


class Mailbox:
    """The emails that were sent, from the first one to the last one."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def messages(self, to: str = "") -> list[EmailMessage]:
        paths = sorted(self.directory.glob("*.eml"))
        found = [
            message_from_bytes(path.read_bytes(), policy=email.policy.default)
            for path in paths
        ]
        return [message for message in found if to in message["To"]]

    def texts(self, to: str) -> list[str]:
        return [plain(message) for message in self.messages(to)]

    def link(self, to: str) -> str:
        """The secret of the last link."""
        text = self.texts(to)[-1]
        found = re.search(r"/#/sign-in/([\w-]+)", text)
        assert found, text
        return found[1]


@pytest.fixture
def mailbox(settings: Settings) -> Mailbox:
    assert settings.mail_directory
    return Mailbox(settings.mail_directory)


class Api:
    """The api, with settings that a test may change."""

    def __init__(
        self, settings: Settings, sessions: sessionmaker[Session], mailbox: Mailbox
    ) -> None:
        self.settings = settings
        self.sessions = sessions
        self.mailbox = mailbox

    def client(self, **changes: Any) -> TestClient:
        """Another browser. The changes are the ones of the settings."""
        app = create_app([PAGE], self.sessions, replace(self.settings, **changes))
        return TestClient(app, base_url=API, headers=FROM_THE_PAGE)

    def signed_in(self, address: str, **changes: Any) -> TestClient:
        """The browser of a customer, who opened the link of the email."""
        client = self.client(**changes)
        asked = client.post("/api/chevetre/links", json={"email": address})
        assert asked.status_code == 202, asked.text
        secret = {"secret": self.mailbox.link(address)}
        opened = client.post("/api/chevetre/session", json=secret)
        assert opened.status_code == 200, opened.text
        return client


@pytest.fixture
def api_of(
    settings: Settings, sessions: sessionmaker[Session], mailbox: Mailbox
) -> Api:
    return Api(settings, sessions, mailbox)


@pytest.fixture
def client(api_of: Api) -> TestClient:
    return api_of.client()


TERMS = "2026-12-24"


class Shop:
    """Chevetre open for business, with the double of Stripe."""

    def __init__(self, api: Api, till: Till) -> None:
        self.api = api
        self.till = till
        self.changes: dict[str, Any] = {
            "stripe": till.settings,
            "terms_version": TERMS,
            "mail_owner": "owner@shop.example",
        }

    def visitor(self) -> TestClient:
        return self.api.client(**self.changes)

    def customer(self, address: str) -> TestClient:
        return self.api.signed_in(address, **self.changes)

    def order(self, client: TestClient, period: str = "month") -> httpx.Response:
        body = {
            "period": period,
            "amount": 1900 if period == "month" else 19000,
            "terms_version": TERMS,
            "accepts_terms": True,
            "as_business": False,
        }
        answer: httpx.Response = client.post("/api/chevetre/checkout", json=body)
        return answer

    def pay(self, client: TestClient, period: str = "month") -> Any:
        """The customer pays on the page of the double, whose events are not delivered yet."""
        answer = self.order(client, period)
        assert answer.status_code == 200, answer.text
        return self.till.double.pay(answer.json()["url"].rpartition("/")[2])

    def subscriber(self, address: str, period: str = "month") -> tuple[TestClient, Any]:
        """A customer who paid, and the subscription in the double."""
        client = self.customer(address)
        subscription = self.pay(client, period)
        self.till.deliver_all(client)
        return client, subscription


@pytest.fixture
def shop(api_of: Api, till: Till) -> Shop:
    return Shop(api_of, till)


@pytest.fixture
def package(publisher: Publisher, shop: Shop) -> Path:
    """A paid solution in the catalogue, and a free one."""
    client = shop.visitor()
    path = publisher.package("1.0.0")
    assert publisher.send(client, path).status_code == 201
    free = publisher.package("1.0.0", slug="sample", free=True)
    assert publisher.send(client, free).status_code == 201
    return path


@pytest.fixture
def reader(shop: Shop, package: Path) -> tuple[TestClient, Any]:
    """A subscriber who asked for the delivery."""
    client, subscription = shop.subscriber("you@customer.example")
    assert client.post("/api/chevetre/delivery").status_code == 200
    return client, subscription
