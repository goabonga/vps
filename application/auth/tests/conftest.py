# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Fixtures of the tests of auth: the service on a real PostgreSQL."""

import os
import secrets
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from auth_sockets import Serve
from auth_world import ISSUER, Clock, Mailbox, World, clients
from sqlalchemy import Engine, event

from vps_auth.keyring import Keyring
from vps_auth.main import create, make_server
from vps_auth.service import Service
from vps_auth.settings import Settings
from vps_auth.vault import Vault
from vps_bdd.engine import create_engine, create_sessions

DIRECTORY = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def auth_migrated(postgresql: Any) -> str:
    """The name of a database after every migration, that the tests copy."""
    url: str = postgresql.create()
    command = [sys.executable, "-m", "alembic", "upgrade", "head"]
    environment = {**os.environ, "DATABASE_URL": url}
    subprocess.run(command, cwd=DIRECTORY, env=environment, check=True)
    return url.rpartition("/")[2]


@pytest.fixture
def auth_database_url(postgresql: Any, auth_migrated: str) -> str:
    url: str = postgresql.create(template=auth_migrated)
    return url


def refuse_two_connections(engine: Engine) -> None:
    """A request that waits for a second connection while it holds one stops the service, as
    soon as there are as many of them as connections."""
    held = threading.local()

    @event.listens_for(engine, "checkout")
    def take(*_: Any) -> None:
        if getattr(held, "count", 0):
            raise AssertionError("this thread already holds a connection")
        held.count = 1

    @event.listens_for(engine, "checkin")
    def give(*_: Any) -> None:
        held.count = 0


@pytest.fixture
def make_world(auth_database_url: str) -> Iterator[Callable[..., World]]:
    engine = create_engine({"DATABASE_URL": auth_database_url})
    refuse_two_connections(engine)

    def make(**changed: Any) -> World:
        clock, mailbox = Clock(), Mailbox("mail.test", 587, "a@auth.test", "u", "p")
        settings = Settings(
            vault=Vault([secrets.token_bytes(32)]),
            issuer=ISSUER,
            product_name="Test accounts",
            sign_up=True,
            clients=clients(),
            mail=mailbox,
            address_header="X-Forwarded-For",
        )
        settings = replace(settings, **changed)
        service = Service(settings, create_sessions(engine), clock)
        keyring = Keyring(service)
        return World(
            service,
            clock,
            mailbox,
            create(service, keyring),
            create(service, keyring, internal=True),
        )

    yield make
    engine.dispose()


@pytest.fixture
def world(make_world: Callable[..., World]) -> World:
    """With one account."""
    made = make_world()
    made.open_account()
    return made


@pytest.fixture
def serve() -> Iterator[Serve]:
    running = []

    def start(app: Any, most: int = 50, one: int | None = None) -> int:
        listening = socket.create_server(("127.0.0.1", 0))
        server = make_server(app, "127.0.0.1", 0, most, one)
        thread = threading.Thread(target=server.run, args=([listening],))
        thread.start()
        running.append((server, thread))
        while not server.started:
            time.sleep(0.01)
        return int(listening.getsockname()[1])

    yield start
    for server, thread in running:
        server.should_exit = True
        thread.join()
