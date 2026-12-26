# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""A real PostgreSQL for the functional tests of every service.

It is the one of this machine, or a container of the image that compose.yaml names.
"""

import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from itertools import count
from pathlib import Path

import psycopg
import pytest

ROOT = Path(__file__).resolve().parent
ALEMBIC = [sys.executable, "-m", "alembic", "--config", str(ROOT / "bdd/alembic.ini")]


def pick_port() -> int:
    """A port of this machine that stays free until a server takes it.

    Not one that the system chooses: it gives them, from 32768, to any connection that opens,
    and a server that starts a little later finds its port taken.
    """
    while True:
        port = 20000 + secrets.randbelow(12000)
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)):
                return port


@pytest.fixture(scope="session")
def free_port() -> Callable[[], int]:
    return pick_port


class Postgresql:
    """A server of its own, whose files are in a directory."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.data = directory / "data"
        self.names = count()
        self.container = ""
        self.process: subprocess.Popen[bytes] | None = None
        self.port = pick_port()
        options = (
            "--username=postgres --auth=trust --no-sync --encoding=UTF8 --locale=C"
            " --wal-segsize=1"
        )
        self.run("initdb", f"--pgdata={self.data}", *options.split())

    def command(self, program: str, *options: str) -> list[str]:
        """Runs a program with the user of the tests, who owns the files."""
        if path := shutil.which(program):
            return [path]
        image = re.search(
            r"image: (\S*postgres:\S+)", (ROOT / "compose.yaml").read_text()
        )
        assert image
        return [
            *("docker", "run", "--network=host", f"--user={os.getuid()}:{os.getgid()}"),
            *(
                f"--volume={self.directory}:{self.directory}",
                "--volume=/etc/passwd:/etc/passwd:ro",
            ),
            *(*options, f"--entrypoint={program}", image[1]),
        ]

    def run(self, program: str, *arguments: str) -> None:
        subprocess.run(
            [*self.command(program, "--rm"), *arguments],
            stdout=subprocess.DEVNULL,
            check=True,
        )

    def start(self, *settings: str) -> None:
        options = [
            "listen_addresses=127.0.0.1",
            "unix_socket_directories=",
            "fsync=off",
        ]
        arguments = [
            f"--{option}" for option in (f"port={self.port}", *options, *settings)
        ]
        command = [
            *self.command("postgres", "--detach"),
            "-D",
            str(self.data),
            *arguments,
        ]
        if command[0] == "docker":
            run = subprocess.run(command, stdout=subprocess.PIPE, text=True, check=True)
            self.container = run.stdout.strip()
        else:
            with (self.directory / "log").open("w") as log:
                self.process = subprocess.Popen(command, stderr=log)
        deadline = time.monotonic() + 60
        while True:
            try:
                return self.execute("SELECT 1")
            except psycopg.OperationalError as error:
                stopped = self.process and self.process.poll() is not None
                if stopped or time.monotonic() > deadline:
                    raise RuntimeError(f"no PostgreSQL:\n{self.read()}") from error
                time.sleep(0.1)

    def read(self) -> str:
        """What the server wrote on its output."""
        if not self.container:
            return (self.directory / "log").read_text()
        command = ["docker", "logs", self.container]
        return subprocess.run(command, capture_output=True, text=True).stderr

    def stop(self) -> None:
        if self.container:
            command = ["docker", "rm", "--force", self.container]
            subprocess.run(command, stdout=subprocess.DEVNULL, check=True)
        if self.process:
            # Without waiting for the clients.
            self.process.send_signal(signal.SIGINT)
            self.process.wait(timeout=20)

    def execute(self, *statements: str) -> None:
        """Runs SQL as the superuser."""
        address = f"host=127.0.0.1 port={self.port} user=postgres dbname=postgres"
        with psycopg.connect(address, autocommit=True) as connection:
            for statement in statements:
                connection.execute(statement.encode())

    def create(self, template: str = "template1") -> str:
        """Creates a database that belongs to the role vps, and gives its URL."""
        name = f"test{next(self.names)}"
        self.execute(f"CREATE DATABASE {name} OWNER vps TEMPLATE {template}")
        return f"postgresql://vps@127.0.0.1:{self.port}/{name}"


@pytest.fixture(scope="session")
def postgresql(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Postgresql]:
    server = Postgresql(tmp_path_factory.mktemp("postgresql"))
    server.start()
    try:
        server.execute("CREATE ROLE vps LOGIN")
        yield server
    finally:
        server.stop()


@pytest.fixture
def empty_database_url(postgresql: Postgresql) -> str:
    """A database of its own for the test, without any table."""
    return postgresql.create()


@pytest.fixture(scope="session")
def migrated(postgresql: Postgresql) -> str:
    """The name of a database after every migration, that the tests copy."""
    url = postgresql.create()
    environment = {**os.environ, "DATABASE_URL": url}
    subprocess.run([*ALEMBIC, "upgrade", "head"], env=environment, check=True)
    return url.rpartition("/")[2]


@pytest.fixture
def database_url(postgresql: Postgresql, migrated: str) -> str:
    """A database of its own for the test, after every migration."""
    return postgresql.create(template=migrated)
