# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Starts and stops the Spaces: it does what the rules of vps_bdd.spaces decide.

Each decision is written before Hugging Face is asked, and what Hugging Face says is written
after. Whenever this process dies, another one reads where things are and goes on.
"""

import contextlib
import logging
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import uuid4

import httpx
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from vps_api.inference.hub import BROKEN, RUNNING, UP, Hub, HubError
from vps_api.inference.settings import Host, Settings
from vps_bdd import spaces

logger = logging.getLogger("uvicorn.error")

# Between two decisions, and between two questions to Hugging Face, in seconds.
TICK = 1.0
# How long a Space that sleeps is left alone: less than what a keeper lasts.
CALM = 15.0
QUESTIONS = 3.0
# After a start, how long the Space may still look stopped.
LATE = 30.0
# Hugging Face stops the Space by itself this long after its last visit, should all else fail.
LAST_RESORT = 900


def now() -> datetime:
    return datetime.now(UTC)


class Keeper:
    """The one Space of a thread."""

    def __init__(
        self,
        sessions: sessionmaker[Session],
        settings: Settings,
        host: Host,
        client: httpx.Client,
        clock: Callable[[], datetime] = now,
    ) -> None:
        self.sessions = sessions
        self.settings = settings
        self.host = host
        self.rules = host.rules
        self.client = client
        self.hub = Hub(client, settings.hub, settings.admin_token)
        self.clock = clock
        self.name = uuid4().hex
        self.asked = self.started = float("-inf")

    def tick(self) -> None:
        with self.sessions.begin() as session:
            if not spaces.claim(session, self.rules.name, self.name, self.clock()):
                return
            action = spaces.decide(
                session, self.rules, self.settings.budget, self.clock()
            )
        if action == "none":
            return
        if action == "start":
            self.started = float("-inf")
        elif time.monotonic() < self.asked + QUESTIONS:
            return
        self.asked = time.monotonic()
        try:
            match action:
                case "start" | "look":
                    self.start()
                case "pause":
                    self.pause()
                case "check":
                    self.check()
        except HubError as error:
            logger.warning("the space %s: %s", self.rules.name, error)
            if error.final and action in ("start", "look"):
                self.broke(str(error))

    def start(self) -> None:
        if not self.host.repository:
            if self.answers():
                self.answered()
            return
        repository = self.host.repository
        runtime = self.hub.runtime(repository)
        if runtime.requested not in (None, self.host.hardware):
            # Its price is not the one that is counted.
            return self.broke("its hardware is not the one of the settings")
        if runtime.stage == RUNNING:
            if self.answers():
                self.answered()
        elif runtime.off and time.monotonic() > self.started + LATE:
            if self.started > float("-inf"):
                return self.broke(f"it stopped while it started: {runtime.stage}")
            limit = self.rules.idle + LAST_RESORT
            if self.rules.price and runtime.sleeps_after != limit:
                self.hub.sleep_after(repository, limit)
            self.hub.start(repository)
            self.started = time.monotonic()
            logger.info("the space %s starts", self.rules.name)

    def pause(self) -> None:
        repository = self.host.repository
        if repository:
            try:
                runtime = self.hub.runtime(repository)
                if runtime.stage in BROKEN:
                    # Not billed, but it could come back by itself.
                    with contextlib.suppress(HubError):
                        self.hub.pause(repository)
                elif not runtime.off:
                    self.hub.pause(repository)
                    # Only a second look tells that it is really stopped.
                    runtime = self.hub.runtime(repository)
            except HubError as error:
                if error.status != 404:
                    raise
                # It was deleted: nothing is billed.
            else:
                if not runtime.off:
                    return
        with self.sessions.begin() as session:
            spaces.paused(session, self.rules, self.clock())
        logger.info("the space %s is stopped", self.rules.name)

    def check(self) -> None:
        with self.sessions() as session:
            stopped = spaces.state_of(session, self.rules.name) == "stopped"
        if self.host.repository:
            runtime = self.hub.runtime(self.host.repository)
            stage, up, off = runtime.stage, runtime.stage in UP, runtime.off
        else:
            up, off = (False, True) if stopped else (self.answers(), False)
            stage = "no answer"
        if stopped and not off:
            with self.sessions.begin() as session:
                if spaces.found_running(session, self.rules, self.clock()):
                    logger.error("the space %s runs without a reason", self.rules.name)
            return
        if not stopped and not up:
            return self.broke(f"it stopped by itself: {stage}")
        with self.sessions.begin() as session:
            spaces.checked(session, self.rules.name, self.clock())

    def answers(self) -> bool:
        """Whether the model is loaded. Both kinds of Spaces have one of these addresses."""
        path = "/health" if self.host.engine in ("llama", "vllm") else "/healthz"
        try:
            answer = self.client.get(
                self.host.url + path, headers=call_headers(self.settings, self.host)
            )
        except httpx.HTTPError:
            return False
        return answer.status_code == 200

    def answered(self) -> None:
        with self.sessions.begin() as session:
            if spaces.answered(session, self.rules, self.clock()):
                logger.info("the space %s is ready", self.rules.name)

    def broke(self, detail: str) -> None:
        logger.error("the space %s failed: %s", self.rules.name, detail)
        with self.sessions.begin() as session:
            spaces.broke(session, self.rules, self.clock(), detail)


def call_headers(settings: Settings, host: Host) -> dict[str, str]:
    """The token only goes to Hugging Face."""
    if not host.repository:
        return {}
    return {"Authorization": f"Bearer {settings.call_token}"}


class Keepers:
    """One thread for each Space: one that does not answer does not hold the others."""

    def __init__(self, sessions: sessionmaker[Session], settings: Settings) -> None:
        self.over = threading.Event()
        self.client = httpx.Client(timeout=10, trust_env=False)
        self.sessions = sessions
        self.keepers = [
            Keeper(sessions, settings, host, self.client) for host in settings.hosts
        ]
        # The Spaces that somebody waits for, or that may run. The others are seldom looked at.
        self.busy: set[str] = set()
        self.threads = [
            threading.Thread(target=self.watch, daemon=True),
        ] + [
            threading.Thread(target=self.run, args=(keeper,), daemon=True)
            for keeper in self.keepers
        ]

    def start(self) -> None:
        for thread in self.threads:
            thread.start()

    def watch(self) -> None:
        """One question for all the Spaces, in place of one for each every second."""
        while not self.over.wait(TICK / 2):
            try:
                with self.sessions.begin() as session:
                    self.busy = spaces.busy(session)
            except SQLAlchemyError:
                # Every keeper looks by itself, and says it.
                self.busy = {keeper.rules.name for keeper in self.keepers}

    def run(self, keeper: Keeper) -> None:
        registered = False
        looked = float("-inf")
        while not self.over.wait(TICK):
            calm = keeper.rules.name not in self.busy
            if registered and calm and time.monotonic() < looked + CALM:
                continue
            looked = time.monotonic()
            try:
                if not registered:
                    with self.sessions.begin() as session:
                        spaces.register(session, [keeper.rules.name])
                    registered = True
                keeper.tick()
            except SQLAlchemyError as error:
                logger.warning("the database does not answer: %s", type(error).__name__)
            except Exception:
                # The thread must not die: a Space would stay on.
                logger.exception("the keeper of %s failed", keeper.rules.name)

    def stop(self) -> None:
        self.over.set()
        for thread in self.threads:
            thread.join(15)
        self.client.close()
