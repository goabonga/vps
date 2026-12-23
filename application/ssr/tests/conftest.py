# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Fixtures of the tests of the ssr."""

import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest


def write_web_dist(folder: Path) -> Path:
    """A stand-in for the build of the web app: what vite build produces, a
    manifest and its assets."""
    (folder / ".vite").mkdir(parents=True)
    (folder / "assets").mkdir()
    entry = {
        "file": "assets/index-test.js",
        "css": ["assets/index-test.css"],
        "isEntry": True,
        "src": "index.html",
    }
    (folder / ".vite" / "manifest.json").write_text(json.dumps({"index.html": entry}))
    (folder / "assets" / "index-test.js").write_text("console.log('test');\n")
    (folder / "assets" / "index-test.css").write_text("body { margin: 0; }\n")
    return folder


@pytest.fixture
def web_dist(tmp_path: Path) -> Path:
    return write_web_dist(tmp_path / "dist")


def wait_until_ready(url: str, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"the server exited with status {process.returncode}")
        try:
            if httpx.get(f"{url}/health", timeout=1).status_code == 200:
                return
        except httpx.TransportError:
            time.sleep(0.1)
    raise RuntimeError(f"the server did not answer on {url}")


@pytest.fixture(scope="session")
def ssr_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    """URL of the ssr under test.

    SSR_BASE_URL when it is set (a container, a deployment); otherwise a
    server started on a free port for the session, with the stand-in build.
    """
    url = os.environ.get("SSR_BASE_URL")
    if url:
        yield url.rstrip("/")
        return
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    command = [sys.executable, "-m", "uvicorn", "vps_ssr.main:app"]
    options = ["--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"]
    web_dist = write_web_dist(tmp_path_factory.mktemp("web") / "dist")
    environment = {**os.environ, "WEB_DIST": str(web_dist), "API_URL": ""}
    process = subprocess.Popen(command + options, env=environment)
    url = f"http://127.0.0.1:{port}"
    try:
        wait_until_ready(url, process)
        yield url
    finally:
        process.terminate()
        process.wait(timeout=10)


@pytest.fixture(scope="session")
def ssr(ssr_url: str) -> Iterator[httpx.Client]:
    with httpx.Client(base_url=ssr_url, timeout=5) as client:
        yield client
