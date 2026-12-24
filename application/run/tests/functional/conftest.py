# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Fixtures of the functional tests of the worker: a real Redis and a real worker.

The worker is the one of the sources, or a container of the image RUN_IMAGE. Redis is
the one of this machine, or a container of the image that compose.yaml names.
"""

import os
import re
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import redis

from vps_run import probe
from vps_run.app import create_app
from vps_run.tasks import VERSION

COMPOSE = Path(__file__).resolve().parents[3] / "compose.yaml"
WORKER = ["worker", "--loglevel", "INFO", "--without-gossip", "--without-mingle"]


def docker(*arguments: str) -> str:
    command = ["docker", *arguments]
    return subprocess.run(
        command, stdout=subprocess.PIPE, text=True, check=True
    ).stdout.strip()


def free_port() -> int:
    with socket.socket() as probed:
        probed.bind(("127.0.0.1", 0))
        port: int = probed.getsockname()[1]
        return port


class Process:
    """A program of this machine, or a container that shares its network."""

    def __init__(
        self,
        command: list[str],
        directory: Path,
        environment: dict[str, str],
        image: str | None = None,
        options: tuple[str, ...] = (),
    ) -> None:
        self.container = ""
        self.directory = directory
        self.log = directory / "log"
        if image:
            variables = [f"--env={name}={value}" for name, value in environment.items()]
            volume = f"--volume={directory.parent}:{directory.parent}:ro"
            self.container = docker(
                *("run", "--detach", "--network=host", volume, *options, *variables),
                *(image, *command),
            )
            return
        with self.log.open("w") as log:
            self.process = subprocess.Popen(
                command,
                env={**os.environ, "TMPDIR": str(directory), **environment},
                stdout=log,
                stderr=subprocess.STDOUT,
            )

    def read(self) -> str:
        """What it wrote on its output."""
        if not self.container:
            return self.log.read_text()
        command = ["docker", "logs", self.container]
        run = subprocess.run(command, capture_output=True, text=True, check=True)
        return run.stdout + run.stderr

    def probe(self, question: str) -> bool:
        """What the probes of Kubernetes run."""
        command = [sys.executable, "-I", "-S", probe.__file__, question]
        environment = {"TMPDIR": str(self.directory)}
        if self.container:
            file = "/app/site-packages/vps_run/probe.py"
            command = ["docker", "exec", self.container, "/usr/bin/python3"]
            command += ["-I", "-S", file, question]
            environment = dict(os.environ)
        run = subprocess.run(command, env=environment, capture_output=True, check=False)
        return run.returncode == 0

    def stop(self) -> None:
        if self.container:
            docker("rm", "--force", self.container)
            return
        self.process.terminate()
        try:
            self.process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()


class Stack:
    """A Redis, and the worker and the clients that use it."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.port = free_port()
        self.processes: list[Process] = []

    def make(self, name: str) -> Path:
        directory = self.directory / name
        directory.mkdir()
        return directory

    def start_redis(self, *options: str) -> None:
        arguments = ["--save", "", *(options or ("--port", str(self.port)))]
        directory = self.make("redis")
        if program := shutil.which("redis-server"):
            process = Process([program, *arguments], directory, {})
        else:
            image = re.search(r"image: (\S*redis:\S+)", COMPOSE.read_text())
            assert image
            command = ["redis-server", *arguments]
            process = Process(command, directory, {}, image[1])
        self.processes.append(process)

    def start_worker(
        self, environment: dict[str, str], tasks: Path | None = None
    ) -> Process:
        """Starts a worker, with the tasks of one more module when it is given."""
        directory = self.make("worker")
        image = os.environ.get("RUN_IMAGE")
        options = ("--read-only", "--cap-drop=ALL", "--tmpfs=/tmp")
        program = [sys.executable, "-m", "celery", "--app", "vps_run.app"]
        # The image has its own command.
        command = [] if image else [*program, *WORKER]
        if tasks:
            command = [*([] if image else program), *WORKER, f"--include={tasks.stem}"]
            path = f"{tasks.parent}:/app/site-packages" if image else str(tasks.parent)
            environment = {**environment, "PYTHONPATH": path}
        process = Process(command, directory, environment, image, options)
        self.processes.append(process)
        return process

    @staticmethod
    def eventually(what: Callable[[], bool], seconds: float = 20) -> bool:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if what():
                return True
            time.sleep(0.2)
        return False

    def wait_for_redis(self, client: redis.Redis) -> None:
        def answers() -> bool:
            try:
                return bool(client.ping())
            except redis.ConnectionError:
                return False

        assert self.eventually(answers), self.processes[0].read()

    @staticmethod
    def ask(environment: dict[str, str]) -> object:
        """Sends the task as another service would, and waits for its result."""
        return create_app(environment).send_task(VERSION).get(timeout=20)

    def stop(self) -> None:
        for process in reversed(self.processes):
            process.stop()


@pytest.fixture
def stack(tmp_path: Path) -> Iterator[Stack]:
    # Containers read it with another user.
    tmp_path.chmod(0o755)
    stack = Stack(tmp_path)
    try:
        yield stack
    finally:
        stack.stop()
