# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: the program that anyone runs to check the log, against a real server."""

import json
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text

from vps_bdd.engine import create_engine, create_sessions
from vps_run.greffier.git import Reading
from vps_run.greffier.note import SigningKey
from vps_run.greffier.register import write_round

VERIFY = Path(__file__).resolve().parents[3] / "greffier/verify.py"
KEY = SigningKey.generate("test/log")
# More than one tile.
TAGS = {f"v1.0.{number}": "a" * 40 for number in range(400)}
Verify = Callable[..., tuple[int, str]]


class Server:
    """An api of its own, on a database that the test changes."""

    def __init__(self, url: str) -> None:
        self.sessions = create_sessions(create_engine({"DATABASE_URL": url}))
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        command = [sys.executable, "-m", "uvicorn", "vps_api.main:app", "--port"]
        self.process = subprocess.Popen(
            [*command, str(port), "--log-level", "warning"], env={"DATABASE_URL": url}
        )
        self.url = f"http://127.0.0.1:{port}/api/greffier"

    def wait(self) -> None:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                httpx.get(self.url)
                return
            except httpx.TransportError:
                time.sleep(0.1)
        raise RuntimeError("the api did not start")

    def write(self, hour: int, tags: dict[str, str]) -> None:
        at = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(hours=hour)
        with self.sessions.begin() as session:
            write_round(session, [Reading("o/a", at, tags)], at, at, KEY)

    def rewrite(self, *statements: str) -> None:
        """What a dishonest owner of the server can do: the triggers do not stop him."""
        with self.sessions.begin() as session:
            session.execute(text("SET LOCAL session_replication_role = replica"))
            for statement in statements:
                session.execute(text(statement))


@pytest.fixture
def server(database_url: str, postgresql: object) -> Iterator[Server]:
    name = database_url.rpartition("/")[2]
    superuser = database_url.replace("//vps@", "//postgres@")
    assert name in superuser
    server = Server(superuser)
    try:
        server.wait()
        server.write(0, TAGS)
        yield server
    finally:
        server.process.terminate()
        server.process.wait(timeout=20)


def verify(*arguments: str | Path, key: str = KEY.verifier) -> tuple[int, str]:
    command = [sys.executable, str(VERIFY), *map(str, arguments), "--key", key]
    run = subprocess.run(command, capture_output=True, text=True, check=False)
    return run.returncode, run.stdout + run.stderr


def test_the_copy_follows_the_log(server: Server, tmp_path: Path) -> None:
    copy, source = tmp_path / "copy", ("--from", f"{server.url}/log")
    status, output = verify("log", copy, *source)
    assert (status, output.splitlines()[-1]) == (0, "OK"), output
    assert "402 entries, 1 rounds, 400 tags, 0 movements" in output

    server.write(1, {**TAGS, "v1.0.0": "b" * 40})
    status, output = verify("log", copy, *source)
    assert "404 entries, 2 rounds, 400 tags, 1 movements" in output, output
    server.process.terminate()
    assert verify("log", copy) == (status, output)


def test_the_past_cannot_be_rewritten(server: Server, tmp_path: Path) -> None:
    """Even by the owner of the key: the copies of the others tell."""
    copy, source = tmp_path / "copy", ("--from", f"{server.url}/log")
    assert verify("log", copy, *source)[0] == 0

    tables = ("entry", "node", "head", "tag", "action")
    server.rewrite(
        "TRUNCATE " + ", ".join(f"greffier_{table}" for table in tables),
    )
    server.write(0, {**TAGS, "v1.0.0": "c" * 40})
    server.write(1, {**TAGS, "v1.0.0": "c" * 40})

    assert verify("log", tmp_path / "new", *source)[0] == 0
    status, output = verify("log", copy, *source)
    assert status == 1
    assert "does not continue the copy" in output


def test_an_entry_that_was_changed_is_seen(server: Server, tmp_path: Path) -> None:
    server.rewrite("UPDATE greffier_entry SET body = replace(body, 'v1.0.7', 'v1.0.8')")

    status, output = verify("log", tmp_path / "copy", "--from", f"{server.url}/log")

    assert status == 1
    assert "WRONG" in output
    assert not (tmp_path / "copy").exists()


@pytest.mark.parametrize("position", [0, 1, 255, 256, 300, 401])
def test_one_entry_is_checked_alone(
    server: Server, tmp_path: Path, position: int
) -> None:
    answer = httpx.get(f"{server.url}/log/entries/{position}").json()
    file = tmp_path / "entry.json"
    file.write_text(json.dumps(answer))
    status, output = verify("entry", file)
    assert (status, output) == (0, f"{answer['body']}\nOK\n")

    for change in (
        {"body": answer["body"].replace("2026", "2025")},
        {"position": position + 1},
        {"proof": answer["proof"].replace("\n402\n", "\n403\n")},
    ):
        file.write_text(json.dumps({**answer, **change}))
        assert verify("entry", file)[0] == 1
    file.write_text(json.dumps(answer))
    other = SigningKey.generate("test/log").verifier
    assert "not signed with this key" in verify("entry", file, key=other)[1]


def test_what_is_not_checked_is_not_ok(tmp_path: Path) -> None:
    assert "holds no copy" in verify("log", tmp_path)[1]
    status, output = verify("log", tmp_path, "--from", "http://log.test/log")
    assert status == 1
    assert "https://" in output
