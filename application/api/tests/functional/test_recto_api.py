# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of Recto Verso: over HTTP, with a real PostgreSQL."""

import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator

import httpx
import pytest
from sqlalchemy import text

from vps_api.recto.example import example
from vps_bdd.engine import create_engine, create_sessions


@pytest.fixture
def client(database_url: str, free_port: Callable[[], int]) -> Iterator[httpx.Client]:
    """An api with its database: the one of the sources, or of the image API_IMAGE."""
    port = free_port()
    options = ["vps_api.main:app", "--host", "127.0.0.1", "--port", str(port)]
    command = [sys.executable, "-m", "uvicorn", *options]
    if image := os.environ.get("API_IMAGE"):
        command = ["docker", "run", "--rm", "--init", "--network=host", "--read-only"]
        command += ["--cap-drop=ALL", "--env=DATABASE_URL", image, *options]
    environment = {**os.environ, "DATABASE_URL": database_url}
    process = subprocess.Popen(command, env=environment)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30) as client:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                try:
                    client.get("/api/health")
                    break
                except httpx.TransportError:
                    time.sleep(0.1)
            yield client
    finally:
        process.terminate()
        process.wait(timeout=20)


def open_log(client: httpx.Client, name: str = "Tool") -> dict[str, str]:
    response = client.post("/api/recto/logs", json={"name": name})
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['key']}"}


def test_a_factur_x_file_is_read_over_http(api: httpx.Client) -> None:
    """Without a database, and in the image: with its own fonts and libraries."""
    file = api.get("/api/recto/examples/workshop-to-correct.pdf").content

    report = api.post("/api/recto/check", content=file, timeout=30).json()

    assert (report["errors"], report["warnings"]) == (2, 2)
    assert report["pages"][0]["image"]


def test_a_logbook_keeps_the_codes_and_nothing_of_the_invoice(
    client: httpx.Client, database_url: str
) -> None:
    key = open_log(client)
    file = example("workshop-to-correct.pdf")

    answer = client.post(
        "/api/recto/log/checks",
        params={"version": "2.4", "brief": True},
        content=file,
        headers=key,
    ).json()

    assert answer["errors"] == 2
    assert "pages" not in answer
    log = client.get("/api/recto/log", headers=key).json()
    assert log["name"] == "Tool"
    (check,) = log["checks"]
    assert check["version"] == "2.4"
    assert check["errors"] == ["RV-FACE-BT-115", "RV-FACE-BT-84"]
    assert log["titles"]["RV-FACE-BT-84"].startswith("IBAN")
    sessions = create_sessions(create_engine({"DATABASE_URL": database_url}))
    with sessions() as session:
        rows = session.execute(
            text(
                "SELECT to_jsonb(c)::text || to_jsonb(l)::text FROM recto_check c, recto_log l"
            )
        ).scalars()
        kept = "".join(rows)
    secret = key["Authorization"].removeprefix("Bearer ")
    for private in ("F-2026-0142", "Brindille", "Quai Vert", "1824", "1324", secret):
        assert private not in kept


def test_a_logbook_only_opens_with_its_key(client: httpx.Client) -> None:
    key = open_log(client)
    client.post("/api/recto/log/checks", content=example("caterer.xml"), headers=key)
    other = open_log(client, "Other")

    assert client.get("/api/recto/log").status_code == 401
    wrong = {"Authorization": "Bearer recto_key_wrong"}
    assert client.get("/api/recto/log", headers=wrong).status_code == 401
    check = client.get("/api/recto/log", headers=key).json()["checks"][0]["id"]
    # The key of another logbook deletes nothing here.
    client.delete(f"/api/recto/log/checks/{check}", headers=other)
    assert len(client.get("/api/recto/log", headers=key).json()["checks"]) == 1
    client.delete(f"/api/recto/log/checks/{check}", headers=key)
    assert client.get("/api/recto/log", headers=key).json()["checks"] == []


def test_a_file_that_cannot_be_read_is_not_recorded(client: httpx.Client) -> None:
    key = open_log(client)

    response = client.post("/api/recto/log/checks", content=b"<a>", headers=key)

    assert response.status_code == 422
    assert client.get("/api/recto/log", headers=key).json()["checks"] == []


def test_a_logbook_is_deleted_at_once_or_when_nobody_opens_it(
    client: httpx.Client, database_url: str
) -> None:
    first, old = open_log(client), open_log(client, "Old")
    client.post("/api/recto/log/checks", content=example("caterer.xml"), headers=first)

    assert client.delete("/api/recto/log", headers=first).status_code == 204
    assert client.get("/api/recto/log", headers=first).status_code == 401

    sessions = create_sessions(create_engine({"DATABASE_URL": database_url}))
    with sessions.begin() as session:
        assert session.scalar(text("SELECT count(*) FROM recto_check")) == 0
        session.execute(
            text("UPDATE recto_log SET used_at = now() - interval '366 days'")
        )
    assert client.get("/api/recto/log", headers=old).status_code == 401
    open_log(client, "New")
    with sessions() as session:
        names = session.scalars(text("SELECT name FROM recto_log")).all()
    assert names == ["New"]
