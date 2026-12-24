# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Runs Alembic as the job of the cluster does: from the sources, or in the image BDD_IMAGE."""

import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

DIRECTORY = Path(__file__).resolve().parents[2]
Alembic = Callable[..., subprocess.Popen[str]]


@pytest.fixture
def alembic(tmp_path: Path) -> Alembic:
    """Starts a command. Its variables are the ones of the job."""

    def start(*arguments: str, **environment: str) -> subprocess.Popen[str]:
        command = [sys.executable, "-m", "alembic", *arguments]
        variables = {**os.environ, **environment}
        if image := os.environ.get("BDD_IMAGE"):
            user = f"--user={os.getuid()}:{os.getgid()}"
            command = [
                *("docker", "run", "--rm", "--network=host", "--read-only"),
                *("--cap-drop=ALL", user, f"--volume={tmp_path}:{tmp_path}:ro"),
                *(f"--env={name}={value}" for name, value in environment.items()),
                *(image, *arguments),
            ]
        return subprocess.Popen(
            command,
            cwd=DIRECTORY,
            env=variables,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

    return start
