# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The migrations, on a real PostgreSQL."""

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import inspect

from vps_bdd.engine import create_engine

DIRECTORY = Path(__file__).resolve().parents[2]


def start(url: str, *arguments: str) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [sys.executable, "-m", "alembic", *arguments],
        cwd=DIRECTORY,
        env={**os.environ, "DATABASE_URL": url},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def finish(process: subprocess.Popen[str]) -> str:
    output, _ = process.communicate(timeout=60)
    assert process.returncode == 0, output
    return output


def tables(url: str) -> list[str]:
    return sorted(inspect(create_engine({"DATABASE_URL": url})).get_table_names())


def test_the_migrations_go_up_down_and_up_again(postgresql: Any) -> None:
    url = postgresql.create()
    finish(start(url, "upgrade", "head"))
    migrated = tables(url)
    assert "account" in migrated
    finish(start(url, "check"))
    finish(start(url, "downgrade", "base"))
    assert tables(url) == ["alembic_version"]
    finish(start(url, "upgrade", "head"))
    assert tables(url) == migrated


def test_runs_at_the_same_time_wait_for_each_other(postgresql: Any) -> None:
    url = postgresql.create()
    outputs = [finish(run) for run in [start(url, "upgrade", "head") for _ in range(4)]]
    assert sum("Running upgrade  ->" in output for output in outputs) == 1
