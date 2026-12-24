# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of décalage: a real api, with a real PostgreSQL."""

import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from datetime import date, timedelta

import httpx
import pytest
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.decalage import TempoDay


@pytest.fixture
def sessions(database_url: str) -> sessionmaker[Session]:
    return create_sessions(create_engine({"DATABASE_URL": database_url}))


@pytest.fixture
def api(database_url: str, free_port: Callable[[], int]) -> Iterator[httpx.Client]:
    """An api for this database: the one of the sources, or of the image API_IMAGE."""
    port = free_port()
    options = ["vps_api.main:app", "--host", "127.0.0.1", "--port", str(port)]
    command = [sys.executable, "-m", "uvicorn", *options]
    if image := os.environ.get("API_IMAGE"):
        command = ["docker", "run", "--rm", "--init", "--network=host", "--read-only"]
        command += ["--cap-drop=ALL", "--env=DATABASE_URL", image, *options]
    process = subprocess.Popen(
        command, env={**os.environ, "DATABASE_URL": database_url}
    )
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=20) as client:
            deadline = time.monotonic() + 20
            while True:
                try:
                    client.get("/api/health").raise_for_status()
                    break
                except httpx.TransportError:
                    assert time.monotonic() < deadline
                    time.sleep(0.1)
            yield client
    finally:
        process.terminate()
        process.wait(timeout=20)


def test_the_reference_has_the_days_of_the_worker(
    api: httpx.Client, sessions: sessionmaker[Session]
) -> None:
    before = api.get("/api/decalage/reference").json()["tempo"]
    after = date.fromisoformat(before["last"]) + timedelta(days=1)
    with sessions.begin() as session:
        session.add(TempoDay(day=after, colour="white"))

    tempo = api.get("/api/decalage/reference").json()["tempo"]
    assert tempo["last"] == after.isoformat()
    assert tempo["white"] == [*before["white"], after.isoformat()]
    assert tempo["red"] == before["red"]
