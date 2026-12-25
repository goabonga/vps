# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Fixtures of the functional tests of the api: a server, or Chevetre in process.

Chevetre has a real PostgreSQL, a catalogue in a directory, and a publisher.
"""

import base64
import email.policy
import hashlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import replace
from datetime import timedelta
from email import message_from_bytes
from email.message import EmailMessage
from pathlib import Path
from types import ModuleType
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from vps_api.chevetre.accounts import digest, new_secret, now
from vps_api.chevetre.package import build
from vps_api.chevetre.settings import Plan, Settings, Stripe
from vps_api.chevetre.signature import sign
from vps_api.inference import engine as inference_engine
from vps_api.inference import keeper, meter
from vps_api.inference.catalogue import MODELS_HERE, Model, read
from vps_api.inference.settings import Host
from vps_api.inference.settings import Settings as InferenceSettings
from vps_api.main import create_app
from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.chevetre import Account, Order, SignedIn, Subscription
from vps_bdd.models.inference import Space, Ticket, Usage
from vps_bdd.spaces import Budget, Rules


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

    def send(self, client: Any, package: Path) -> Any:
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


def load_double(name: str = "stripe_double") -> ModuleType:
    """The double of Stripe, or of Hugging Face, which are not part of a package."""
    path = Path(__file__).resolve().parents[2] / f"tests/integration/{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # Its dataclasses look for it there.
    sys.modules[name] = module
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

    def deliver(self, client: TestClient, event: Any, **options: Any) -> Any:
        body = json.dumps(event).encode()
        headers = {"Stripe-Signature": self.module.signature(body, **options)}
        answer = client.post("/api/chevetre/stripe", content=body, headers=headers)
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

    @staticmethod
    def text(message: EmailMessage) -> str:
        """What a reader without HTML shows."""
        body = message.get_body(("plain",))
        assert body
        return str(body.get_content())

    def link(self, to: str) -> str:
        """The secret of the last link."""
        text = self.text(self.messages(to)[-1])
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

    def order(self, client: TestClient, period: str = "month") -> Any:
        body = {
            "period": period,
            "amount": 1900 if period == "month" else 19000,
            "terms_version": TERMS,
            "accepts_terms": True,
            "as_business": False,
        }
        answer = client.post("/api/chevetre/checkout", json=body)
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


# The inference: the gateway on a port, and a double of Hugging Face on another one.

CENT = 10_000


class Server:
    """An application on a port of this machine, in a thread."""

    def __init__(self, app: Any, port: int) -> None:
        self.url = f"http://127.0.0.1:{port}"
        config = uvicorn.Config(app, port=port, log_level="error", lifespan="on")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        while not self.server.started:
            assert self.thread.is_alive()
            time.sleep(0.01)

    def close(self) -> None:
        self.server.should_exit = True
        self.thread.join(20)
        assert not self.thread.is_alive()


def until(true: Callable[[], Any], seconds: float = 10) -> Any:
    """Waits for something to become true, and gives it."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := true():
            return found
        time.sleep(0.02)
    raise AssertionError("it did not happen in time")


class Gateway:
    """The api, its customers, and Hugging Face behind it."""

    def __init__(
        self,
        sessions: sessionmaker[Session],
        settings: Settings,
        port: Callable[[], int],
        hub_module: ModuleType,
    ) -> None:
        self.sessions = sessions
        self.port = port
        self.double = hub_module.Double()
        self.hub = Server(hub_module.create_app(self.double), port())
        plans = (
            Plan("small", "Small", 900, 9000, 1, 1000, "p_small", "p_small_year"),
            Plan("large", "Large", 2900, 29000, 100, 1000, "p_large", "p_large_year"),
        )
        self.settings = replace(settings, plans=plans, mail_owner="owner@shop.example")
        rich = 100_000 * CENT
        self.inference = InferenceSettings(
            hosts=tuple(self.host(name) for name in hub_module.NAMES),
            budget=Budget(rich, rich, rich, rich),
            hub=self.hub.url,
            admin_token=hub_module.ADMIN,
            call_token=hub_module.CALL,
            wait=10,
        )
        self.servers: list[Server] = []
        self.clients: list[httpx.Client] = []

    def host(
        self, name: str, catalogue: Mapping[str, Model] | None = None, **rules: Any
    ) -> Host:
        values = {"price": 30_000, "slots": 2, "idle": 1, "start": 20, "lease": 20}
        models = (catalogue or read([MODELS_HERE])).values()
        engine = next(one.engine for one in models if one.machine == name)
        return Host(
            Rules(name=name, **{**values, **rules}),
            f"{self.hub.url}/run/{name}",
            f"example/{name}",
            "cpu-upgrade",
            engine,
        )

    def rules(self, name: str, **rules: Any) -> None:
        """Other rules for a Space, before the start."""
        hosts = tuple(
            self.host(name, **rules) if host.rules.name == name else host
            for host in self.inference.hosts
        )
        self.inference = replace(self.inference, hosts=hosts)

    def start(self, **changes: Any) -> Server:
        """A process of the api. There may be several."""
        app = create_app(
            [PAGE], self.sessions, self.settings, replace(self.inference, **changes)
        )
        server = Server(app, self.port())
        self.servers.append(server)
        return server

    @property
    def url(self) -> str:
        if not self.servers:
            self.start()
        return self.servers[0].url

    def client(self, headers: dict[str, str]) -> httpx.Client:
        client = httpx.Client(base_url=self.url, headers=headers, timeout=30)
        self.clients.append(client)
        return client

    def account(self, email: str, plan: str = "large", status: str = "active") -> UUID:
        """A customer who paid ten days ago, and asked for the service to begin."""
        account, order = uuid4(), uuid4()
        with self.sessions.begin() as session:
            session.add(Account(id=account, email=email))
            session.flush()
            if plan:
                session.add(
                    Subscription(
                        id=f"sub_{account}",
                        account_id=account,
                        status=status,
                        price_id=f"p_{plan}",
                        period="month",
                        started_at=now() - timedelta(days=10),
                        period_start=now() - timedelta(days=10),
                        period_end=now() + timedelta(days=20),
                        synced_at=now(),
                    )
                )
                session.add(
                    Order(
                        id=order,
                        account_id=account,
                        plan=plan,
                        period="month",
                        amount=900,
                        currency="eur",
                        terms_version="1",
                        as_business=False,
                        stripe_subscription_id=f"sub_{account}",
                        delivery_asked_at=now(),
                    )
                )
        return account

    def key(self, account: UUID, limit: int | None = None) -> tuple[UUID, str]:
        with self.sessions.begin() as session:
            key, secret = meter.new_key(session, account, "tests", limit)
            return key.id, secret

    def customer(self, email: str = "one@customer.example", **about: Any) -> Any:
        """A program with a key of a new customer."""
        _, secret = self.key(self.account(email, **about))
        return self.client({"Authorization": f"Bearer {secret}"})

    def browser(self, account: UUID) -> httpx.Client:
        """The page, signed in."""
        secret = new_secret()
        with self.sessions.begin() as session:
            session.add(
                SignedIn(
                    token_hash=digest(secret),
                    account_id=account,
                    expires_at=now() + timedelta(days=1),
                )
            )
        return self.client(
            {
                "Cookie": f"__Host-chevetre={secret}",
                "Origin": PAGE,
                "X-Chevetre": "1",
            }
        )

    def space(self, name: str) -> Space:
        with self.sessions() as session:
            return session.get_one(Space, name)

    def usages(self) -> list[Usage]:
        with self.sessions() as session:
            return list(session.scalars(select(Usage).order_by(Usage.created_at)))

    def waiting(self) -> int:
        with self.sessions() as session:
            return len(session.scalars(select(Ticket)).all())

    def close(self) -> None:
        for client in self.clients:
            client.close()
        for server in self.servers:
            server.close()
        self.hub.close()


@pytest.fixture(scope="session")
def hub_module() -> ModuleType:
    return load_double("hub_double")


@pytest.fixture
def gateway(
    sessions: sessionmaker[Session],
    settings: Settings,
    free_port: Callable[[], int],
    hub_module: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Gateway]:
    monkeypatch.setattr(keeper, "TICK", 0.03)
    monkeypatch.setattr(keeper, "QUESTIONS", 0.03)
    monkeypatch.setattr(keeper, "LATE", 1)
    monkeypatch.setattr(inference_engine, "ASK", 0.03)
    made = Gateway(sessions, settings, free_port, hub_module)
    yield made
    made.close()


@pytest.fixture(scope="session")
def photo() -> bytes:
    """A small JPEG, made by hand: the api has no library of pictures."""
    return jpeg()


def jpeg(
    width: int = 640, height: int = 480, *segments: bytes, tail: bytes = b""
) -> bytes:
    """The structure of a JPEG. Its compressed data mean nothing."""

    def segment(marker: int, data: bytes) -> bytes:
        return bytes([0xFF, marker]) + (len(data) + 2).to_bytes(2, "big") + data

    size = height.to_bytes(2, "big") + width.to_bytes(2, "big")
    stream = io.BytesIO()
    stream.write(b"\xff\xd8")
    stream.write(segment(0xE0, b"JFIF\0\1\1\0\0\1\0\1\0\0"))
    for one in segments:
        stream.write(one)
    stream.write(segment(0xC0, b"\x08" + size + b"\x03\x01\x22\0\x02\x11\1\x03\x11\1"))
    stream.write(segment(0xDA, b"\x03\x01\0\x02\x11\x03\x11\0\x3f\0"))
    stream.write(b"\x12\xff\0\x34" * 50 + tail + b"\xff\xd9")
    return stream.getvalue()
