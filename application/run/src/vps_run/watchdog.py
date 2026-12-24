# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Pauses the Spaces that are billed and that nobody looks after any more.

The api starts and pauses the Spaces. This process shares nothing with it but the database: it
still works when the api does not. It never starts anything.

python3 -m vps_run.watchdog
"""

import json
import logging
import os
import time
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd import spaces
from vps_run.probe import BEAT_FILE

logger = logging.getLogger("vps_run.watchdog")

HUB = "https://huggingface.co"
FREE = "cpu-basic"
# What Hugging Face bills, "when a Space is Starting or Running".
BILLED = ("RUNNING", "RUNNING_BUILDING", "APP_STARTING", "RUNNING_APP_STARTING")
INTERVAL = 30.0
# Without the database, nobody can tell who uses a Space: then everything stops.
BLIND = 600.0


@dataclass(frozen=True)
class Watched:
    """A Space, with the name that it has in the database."""

    name: str
    repository: str


class NoRedirection(urllib.request.HTTPRedirectHandler):
    """The token must not follow to another address."""

    def redirect_request(self, *_: object) -> None:
        return None


class Watchdog:
    def __init__(
        self,
        watched: tuple[Watched, ...],
        hub: str,
        token: str,
        sessions: sessionmaker[Session],
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.watched = watched
        self.hub = hub
        self.token = token
        self.sessions = sessions
        self.clock = clock
        self.seen = clock()
        self.opener = urllib.request.build_opener(
            NoRedirection, urllib.request.ProxyHandler({})
        )

    def look(self) -> list[str]:
        """Looks at each Space once, and gives the names of those that it paused."""
        paused = []
        for one in self.watched:
            Path(BEAT_FILE).touch()
            try:
                stage = self.ask(one, "GET", "runtime").get("stage")
                if stage in BILLED and self.abandoned(one):
                    self.ask(one, "POST", "pause")
                    logger.warning(
                        "the space %s was billed for nobody: paused", one.name
                    )
                    paused.append(one.name)
            except (OSError, ValueError) as error:
                # The next turn tries again.
                logger.error("the space %s: %s", one.name, type(error).__name__)
        return paused

    def abandoned(self, one: Watched) -> bool:
        try:
            with self.sessions.begin() as session:
                lost = spaces.abandoned(session, one.name, 1, datetime.now(UTC))
            self.seen = self.clock()
            return lost
        except SQLAlchemyError as error:
            logger.error("the database does not answer: %s", type(error).__name__)
            return self.clock() - self.seen > BLIND

    def ask(self, one: Watched, method: str, action: str) -> dict[str, object]:
        url = f"{self.hub}/api/spaces/{one.repository}/{action}"
        request = urllib.request.Request(  # noqa: S310
            url, method=method, headers={"Authorization": f"Bearer {self.token}"}
        )
        with self.opener.open(request, timeout=10) as answer:
            found = json.loads(answer.read(1_000_000))
        return found if isinstance(found, dict) else {}


def create(environment: Mapping[str, str], sessions: sessionmaker[Session]) -> Watchdog:
    """The watchdog of the paid Spaces of INFERENCE_SPACES, the same setting as the api."""
    hub = (environment.get("INFERENCE_HUB_URL") or HUB).rstrip("/")
    token = environment.get("HF_ADMIN_TOKEN", "").strip()
    if not hub.startswith(("https://", "http://")) or not token:
        raise ValueError("the watchdog needs HF_ADMIN_TOKEN, and the address of a hub")
    watched = tuple(
        Watched(one["name"], one["repository"])
        for one in json.loads(environment.get("INFERENCE_SPACES") or "[]")
        if one.get("repository") and one.get("hardware") != FREE
    )
    return Watchdog(watched, hub, token, sessions)


def main() -> None:
    from vps_run.database import sessions

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    watchdog = create(os.environ, sessions)
    logger.info("%s spaces are watched", len(watchdog.watched))
    while True:
        Path(BEAT_FILE).touch()
        watchdog.look()
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
