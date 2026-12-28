# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The migrations, from the sources or in the image AUTH_IMAGE, on a real PostgreSQL."""

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from migration_checks import check_migrations
from sqlalchemy import inspect, text

from vps_auth.service import BOUNDS
from vps_bdd.engine import create_engine

# They run the image, when there is one.
pytestmark = pytest.mark.image

DIRECTORY = Path(__file__).resolve().parents[2]


def start(url: str, *arguments: str) -> subprocess.Popen[str]:
    command = [sys.executable, "-m"]
    if image := os.environ.get("AUTH_IMAGE"):
        options = ("--rm", "--network=host", "--read-only", "--cap-drop=ALL")
        command = ["docker", "run", *options, f"--env=DATABASE_URL={url}", image]
    return subprocess.Popen(
        [*command, "alembic", *arguments],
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


def test_each_migration_can_be_undone_and_spares_the_previous_release(
    postgresql: Any,
) -> None:
    """See migration_checks.py. A migration that makes a table needs a file of rows."""

    def run(url: str, *arguments: str) -> tuple[bool, str]:
        process = start(url, *arguments)
        output, _ = process.communicate(timeout=60)
        return process.returncode == 0, output

    def copy(url: str) -> str:
        return str(postgresql.create(template=url.rpartition("/")[2]))

    url = postgresql.create()
    scripts = ScriptDirectory.from_config(Config(DIRECTORY / "alembic.ini"))
    check_migrations(scripts, url, run, copy, Path(__file__).parent / "rows")
    assert "account" in tables(url)


def test_the_models_and_the_migrations_agree(auth_database_url: str) -> None:
    finish(start(auth_database_url, "check"))


def test_runs_at_the_same_time_wait_for_each_other(postgresql: Any) -> None:
    url = postgresql.create()
    outputs = [finish(run) for run in [start(url, "upgrade", "head") for _ in range(4)]]
    assert sum("Running upgrade  ->" in output for output in outputs) == 1


def test_a_migration_takes_the_time_that_it_needs(postgresql: Any) -> None:
    """The limits of the requests are not the ones of the migrations."""
    with create_engine({"DATABASE_URL": postgresql.create()}).connect() as connection:
        for name in BOUNDS:
            assert connection.scalar(text(f"SHOW {name}")) == "0"


def test_the_table_of_the_emails_goes_back_alone(postgresql: Any) -> None:
    """The release of before ignores it: an account that it removes takes its emails too."""
    url = postgresql.create()
    finish(start(url, "upgrade", "ce2de329c362"))
    before = tables(url)
    engine = create_engine({"DATABASE_URL": url})
    with engine.begin() as db:
        for name in ("me", "other"):
            db.execute(
                text(
                    "WITH made AS (INSERT INTO account (id, email, password)"
                    " VALUES (gen_random_uuid(), :email, 'hash') RETURNING id)"
                    " INSERT INTO address (id, account_id, email, added_at)"
                    " SELECT :number, id, :email, now() FROM made"
                ),
                {"email": f"{name}@mail.test", "number": len(name)},
            )
    finish(start(url, "upgrade", "head"))
    with engine.begin() as db:
        db.execute(
            text(
                "INSERT INTO waiting_email (id, account_id, asked, sealed, written_at,"
                " expires_at, next_at) SELECT gen_random_uuid(), id, false, 'sealed',"
                " now(), now(), now() FROM account"
            )
        )
        db.execute(text("DELETE FROM account WHERE email = 'me@mail.test'"))
        assert db.scalar(text("SELECT count(*) FROM waiting_email")) == 1
    engine.dispose()
    finish(start(url, "downgrade", "ce2de329c362"))
    assert tables(url) == before
    with engine.connect() as db:
        assert db.scalars(text("SELECT email FROM account")).all() == [
            "other@mail.test"
        ]
    engine.dispose()
