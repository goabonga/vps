# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The watchdog, with a real database and the double of Hugging Face."""

import importlib.util
import json
import sys
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
import uvicorn
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd import spaces
from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.chevetre import Account
from vps_bdd.models.inference import Space
from vps_bdd.spaces import Budget, Rules
from vps_run import watchdog
from vps_run.watchdog import Watchdog

RICH = Budget(*[100_000_000] * 4)
RULES = Rules("photo", price=30_000)


@pytest.fixture
def sessions(database_url: str) -> Iterator[sessionmaker[Session]]:
    engine = create_engine({"DATABASE_URL": database_url})
    yield create_sessions(engine)
    engine.dispose()


@pytest.fixture
def hub(free_port: Callable[[], int]) -> Iterator[Any]:
    path = Path(__file__).resolve().parents[3] / "tests/integration/hub_double.py"
    spec = importlib.util.spec_from_file_location("hub_double", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["hub_double"] = module
    spec.loader.exec_module(module)
    double = module.Double()
    port = free_port()
    config = uvicorn.Config(module.create_app(double), port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    double.url, double.token = f"http://127.0.0.1:{port}", module.ADMIN
    yield double
    server.should_exit = True
    thread.join(10)


def dog(hub: Any, sessions: sessionmaker[Session]) -> Watchdog:
    listed = [
        {"name": "photo", "repository": "example/photo", "hardware": "cpu-upgrade"},
        {"name": "chat", "repository": "example/chat", "hardware": "cpu-basic"},
        {"name": "rerank", "url": "http://10.0.0.1"},
    ]
    environment = {
        "INFERENCE_SPACES": json.dumps(listed),
        "INFERENCE_HUB_URL": hub.url,
        "HF_ADMIN_TOKEN": hub.token,
    }
    return watchdog.create(environment, sessions)


def used(sessions: sessionmaker[Session], **change: Any) -> None:
    """A Space that runs, with a request on it."""
    moment = datetime.now(UTC)
    account = uuid4()
    with sessions.begin() as session:
        session.add(Account(id=account, email="one@customer.example"))
        session.flush()
        spaces.register(session, ["photo"])
        space = session.get_one(Space, "photo")
        space.state, space.state_since = "ready", moment
        space.keeper, space.keeper_until = "api", moment + timedelta(seconds=30)
        space.paid_until = moment + timedelta(minutes=10)
        session.flush()
        ticket = spaces.enter(session, RULES, account, RICH, moment)
        assert spaces.ask(session, RULES, ticket, RICH, moment).lease_until
        for name, value in change.items():
            setattr(space, name, value)


def test_only_what_is_paid_is_watched(
    hub: Any, sessions: sessionmaker[Session]
) -> None:
    assert [one.name for one in dog(hub, sessions).watched] == ["photo"]


def test_a_space_that_is_used_goes_on(
    hub: Any, sessions: sessionmaker[Session]
) -> None:
    used(sessions)
    hub.spaces["photo"].move("RUNNING")
    assert dog(hub, sessions).look() == []
    assert hub.spaces["photo"].stage == "RUNNING"


def test_a_request_is_not_cut_because_the_keeper_died(
    hub: Any, sessions: sessionmaker[Session]
) -> None:
    used(sessions, keeper_until=datetime.now(UTC) - timedelta(hours=1))
    hub.spaces["photo"].move("RUNNING")
    assert dog(hub, sessions).look() == []


def test_a_space_without_an_api_is_paused(
    hub: Any, sessions: sessionmaker[Session]
) -> None:
    """Nobody ever wrote about it, then nobody keeps it."""
    hub.spaces["photo"].move("RUNNING")
    watching = dog(hub, sessions)
    assert watching.look() == ["photo"]
    assert hub.spaces["photo"].stage == "PAUSED"
    assert watching.look() == []


def test_a_space_that_is_not_paid_any_more_is_paused(
    hub: Any, sessions: sessionmaker[Session]
) -> None:
    used(sessions, paid_until=datetime.now(UTC) - timedelta(seconds=1))
    hub.spaces["photo"].move("RUNNING")
    assert dog(hub, sessions).look() == ["photo"]


def test_a_refusal_is_tried_again(hub: Any, sessions: sessionmaker[Session]) -> None:
    hub.spaces["photo"].move("RUNNING")
    watching = dog(hub, sessions)
    hub.failures = [500]
    assert watching.look() == []
    assert watching.look() == ["photo"]


def test_without_a_database_it_waits_then_pauses(
    hub: Any, free_port: Callable[[], int]
) -> None:
    nowhere = f"postgresql://vps@127.0.0.1:{free_port()}/vps"
    engine = create_engine({"DATABASE_URL": nowhere})
    watching = dog(hub, create_sessions(engine))
    hub.spaces["photo"].move("RUNNING")
    assert watching.look() == []
    began = watching.seen
    watching.clock = lambda: began + watchdog.BLIND + 1
    assert watching.look() == ["photo"]


def test_it_does_not_start_without_its_token() -> None:
    with pytest.raises(ValueError, match="HF_ADMIN_TOKEN"):
        watchdog.create({}, sessionmaker())
