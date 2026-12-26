# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The applications that are known: the ones of the settings, and the ones of the database.

The settings win: an application that is in both is the one of the settings, and the other one
is told in the log. Every process reads the database again every 2 seconds.
"""

import json
import threading
import time
from collections.abc import Callable, ItemsView, Iterator, Mapping, ValuesView
from dataclasses import replace

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from vps_auth.models import Application, ApplicationSecret
from vps_auth.protocol.clients import Client
from vps_auth.service import EVENTS, Service, logger
from vps_auth.settings import read_declaration

# Seconds. How soon a change is seen everywhere.
EVERY = 2.0
# When the database was not read for that long, the applications that it had are not known any
# more: one of them may have been disabled since.
OLDEST = 30.0


class Applications(Mapping[str, Client]):
    """Who reads it gets what was read last, and never waits: neither for the database, nor for
    who is reading it. Look for a name once: it may be gone the second time."""

    def __init__(
        self,
        declared: Mapping[str, Client],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.declared = dict(declared)
        self.clock = clock
        self.known = self.declared
        self.read_at = clock()
        self.reading = threading.Lock()
        self.told: set[str] = set()

    @property
    def now(self) -> dict[str, Client]:
        fresh = self.clock() - self.read_at <= OLDEST
        return self.known if fresh else self.declared

    def __getitem__(self, name: str) -> Client:
        return self.now[name]

    def __iter__(self) -> Iterator[str]:
        return iter(self.now)

    def __len__(self) -> int:
        return len(self.now)

    def values(self) -> ValuesView[Client]:
        return self.now.values()

    def items(self) -> ItemsView[str, Client]:
        return self.now.items()

    def refresh(self, service: Service) -> None:
        """Never called in a transaction: it needs a connection of its own.

        One at a time: the last one that reads is the last one that writes.
        """
        with self.reading:
            started = self.clock()
            with service.sessions() as db:
                added = self.read(service, db)
            # In one go, and finished: who reads sees all of it, or what was there before.
            self.known, self.read_at = {**added, **self.declared}, started

    def read(self, service: Service, db: Session) -> dict[str, Client]:
        rows = db.scalars(select(Application).where(Application.disabled_at.is_(None)))
        digests: dict[str, list[str]] = {}
        valid = or_(
            ApplicationSecret.ends_at.is_(None),
            ApplicationSecret.ends_at > service.now(),
        )
        # The one that replaces has no end: it comes first.
        order = ApplicationSecret.ends_at.desc().nulls_first()
        for secret in db.scalars(
            select(ApplicationSecret).where(valid).order_by(order)
        ):
            digests.setdefault(secret.application_id, []).append(secret.digest)
        found, wrong = {}, set()
        for row in rows:
            if row.id in self.declared:
                wrong.add(row.id)
                self.tell(row.id, "it is in the settings too, that win")
                continue
            try:
                client = read_declaration({**row.declaration, "id": row.id})
            except ValueError as error:
                # The rules may have changed since. The others are not stopped for it.
                wrong.add(row.id)
                self.tell(row.id, str(error))
                continue
            first, second, *_ = [*digests.get(row.id, []), "", ""]
            found[row.id] = replace(client, secret_digest=first, previous_digest=second)
        self.told &= wrong
        return found

    def tell(self, name: str, why: str) -> None:
        """Once, until it is right again."""
        if name not in self.told:
            self.told.add(name)
            EVENTS.labels("application-ignored").inc()
            line = {"event": "application-ignored", "client": name, "why": why}
            logger.error(json.dumps(line))


def with_applications(service: Service) -> Service:
    """The same service, with the applications of the database. Its copies share them."""
    settings = service.settings
    clients = Applications(settings.clients)
    return replace(service, settings=replace(settings, clients=clients))


def refresh(service: Service) -> None:
    """Reads the applications again, unless they are only the ones of the settings."""
    clients = service.settings.clients
    if isinstance(clients, Applications):
        clients.refresh(service)


class Reader(threading.Thread):
    """Reads them until it is stopped. An application that does not answer to a sign-out never
    delays it: that is the work of another thread."""

    def __init__(self, service: Service) -> None:
        super().__init__(name="applications", daemon=True)
        self.service = service
        self.stopping = threading.Event()
        self.failed = False

    def run(self) -> None:
        while not self.stopping.wait(EVERY):
            self.turn()

    def turn(self) -> None:
        try:
            refresh(self.service)
            self.failed = False
        except Exception as error:
            if not self.failed:
                line = {"event": "applications-not-read", "why": type(error).__name__}
                logger.error(json.dumps(line))
            self.failed = True

    def stop(self) -> None:
        self.stopping.set()
        self.join(timeout=10)
