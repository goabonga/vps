# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The accounts, for the tests of the services that use them."""

import os
import secrets
import subprocess
import sys
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

import httpx
from auth_world import DIRECTORY, ISSUER, Clock, Mailbox, World

from vps_auth.background import tell
from vps_auth.keyring import Keyring
from vps_auth.main import create
from vps_auth.protocol.clients import Client
from vps_auth.service import Service
from vps_auth.settings import Settings
from vps_auth.vault import Vault
from vps_bdd.engine import create_engine, create_sessions


def migrated_database(postgresql: Any) -> str:
    """The name of a database after every migration, that the tests copy."""
    url: str = postgresql.create()
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=DIRECTORY,
        env={**os.environ, "DATABASE_URL": url},
        check=True,
    )
    return url.rpartition("/")[2]


@contextmanager
def open_world(url: str, clients: Mapping[str, Client]) -> Iterator[World]:
    """The service on this database, with one account."""
    engine = create_engine({"DATABASE_URL": url})
    clock, mailbox = Clock(), Mailbox("mail.test", 587, "a@auth.test", "u", "p")
    settings = Settings(
        vault=Vault([secrets.token_bytes(32)]),
        issuer=ISSUER,
        sign_up=True,
        clients=dict(clients),
        mail=mailbox,
        address_header="X-Forwarded-For",
    )
    service = Service(settings, create_sessions(engine), clock)
    keyring = Keyring(service)
    public, internal = create(service, keyring), create(service, keyring, internal=True)
    world = World(service, clock, mailbox, public, internal)
    world.open_account()
    try:
        yield world
    finally:
        engine.dispose()


def tell_applications(world: World, client: httpx.Client) -> int:
    """Sends the notices that wait, through this client. How many were tried."""
    return tell(world.service, Keyring(world.service), client)
