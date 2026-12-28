# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: the api and a real PostgreSQL, that comes and goes."""

import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

# They run the image, when there is one.
pytestmark = pytest.mark.image


def eventually(what: Callable[[], bool], seconds: float = 20) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if what():
            return True
        time.sleep(0.2)
    return False


@pytest.fixture
def server(postgresql: Any, tmp_path: Path) -> Iterator[Any]:
    """A PostgreSQL that the test starts and stops."""
    server = type(postgresql)(tmp_path)
    try:
        yield server
    finally:
        server.stop()


@pytest.fixture
def client(server: Any, free_port: Callable[[], int]) -> Iterator[httpx.Client]:
    """An api for this server: the one of the sources, or of the image API_IMAGE."""
    port = free_port()
    environment = {"DATABASE_URL": f"postgresql://vps@127.0.0.1:{server.port}/vps"}
    options = ["vps_api.main:app", "--host", "127.0.0.1", "--port", str(port)]
    command = [sys.executable, "-m", "uvicorn", *options]
    if image := os.environ.get("API_IMAGE"):
        command = ["docker", "run", "--rm", "--init", "--network=host", "--read-only"]
        command += ["--cap-drop=ALL", "--env=DATABASE_URL", image, *options]
    process = subprocess.Popen(command, env={**os.environ, **environment})
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=20) as client:
            yield client
    finally:
        process.terminate()
        process.wait(timeout=20)


def test_the_api_is_only_ready_with_its_database(
    server: Any, client: httpx.Client
) -> None:
    def status(path: str) -> int:
        try:
            return client.get(path).status_code
        except httpx.TransportError:
            return 0

    assert eventually(lambda: status("/api/health") == 200)
    assert status("/api/ready") == 503

    server.start()
    server.execute("CREATE ROLE vps LOGIN", "CREATE DATABASE vps OWNER vps")
    assert status("/api/ready") == 200

    server.stop()
    assert status("/api/ready") == 503
    assert status("/api/health") == 200

    server.start()
    assert status("/api/ready") == 200
