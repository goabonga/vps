# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: the migrations and the sessions, on a real PostgreSQL."""

import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import trustme
from alembic.config import Config
from alembic.script import ScriptDirectory
from migration_checks import check_migrations
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import OperationalError

from vps_bdd.engine import create_engine, create_sessions

# They run the image, when there is one.
pytestmark = pytest.mark.image

DIRECTORY = Path(__file__).resolve().parents[2]
Alembic = Callable[..., subprocess.Popen[str]]


def finish(process: subprocess.Popen[str]) -> str:
    """The output of a command that must succeed."""
    output, _ = process.communicate(timeout=60)
    assert process.returncode == 0, output
    return output


def tables(url: str) -> list[str]:
    return sorted(inspect(create_engine({"DATABASE_URL": url})).get_table_names())


def test_each_migration_can_be_undone_and_spares_the_previous_release(
    alembic: Alembic, postgresql: Any, empty_database_url: str
) -> None:
    """See migration_checks.py. A migration that makes a table needs a file of rows."""

    def run(url: str, *arguments: str) -> tuple[bool, str]:
        process = alembic(*arguments, DATABASE_URL=url)
        output, _ = process.communicate(timeout=60)
        return process.returncode == 0, output

    def copy(url: str) -> str:
        return str(postgresql.create(template=url.rpartition("/")[2]))

    scripts = ScriptDirectory.from_config(Config(DIRECTORY / "alembic.ini"))
    rows = Path(__file__).parent / "rows"
    check_migrations(scripts, empty_database_url, run, copy, rows)
    assert "alembic_version" in tables(empty_database_url)


def test_the_models_and_the_migrations_agree(
    alembic: Alembic, database_url: str
) -> None:
    """Else, `make migration` writes the missing one."""
    finish(alembic("check", DATABASE_URL=database_url))


def test_runs_at_the_same_time_wait_for_each_other(
    alembic: Alembic, empty_database_url: str
) -> None:
    runs = [
        alembic("upgrade", "head", DATABASE_URL=empty_database_url) for _ in range(4)
    ]

    outputs = [finish(run) for run in runs]
    assert sum("Running upgrade  ->" in output for output in outputs) == 1


def test_a_migration_that_fails_leaves_the_database_as_it_was(
    alembic: Alembic, empty_database_url: str, tmp_path: Path
) -> None:
    migration = """
from alembic import op

revision = "broken"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE TABLE half (id integer)")
    op.execute("SELECT * FROM missing")
"""
    versions = tmp_path / "versions"
    versions.mkdir()
    (versions / "broken.py").write_text(migration)
    configuration = tmp_path / "alembic.ini"
    configuration.write_text(
        "[alembic]\nscript_location = vps_bdd:migrations\n"
        f"path_separator = os\nversion_locations = {versions}\n"
    )

    run = alembic(
        *("--config", str(configuration), "upgrade", "head"),
        DATABASE_URL=empty_database_url,
    )
    output, _ = run.communicate(timeout=60)

    assert run.returncode != 0
    assert 'relation "missing" does not exist' in output
    assert tables(empty_database_url) == []


@pytest.mark.parametrize("before", ["base", "first", "second", "third"])
def test_going_back_ends_at_the_revision_from_anywhere(
    alembic: Alembic, empty_database_url: str, tmp_path: Path, before: str
) -> None:
    """The two commands of the chart with `goBack`: also on a new server, or twice."""
    versions = tmp_path / "versions"
    versions.mkdir()
    previous = None
    for name in ("first", "second", "third"):
        (versions / f"{name}.py").write_text(
            f"from alembic import op\nrevision = {name!r}\n"
            f"down_revision = {previous!r}\n"
            f"def upgrade(): op.execute('CREATE TABLE {name} (id integer)')\n"
            f"def downgrade(): op.execute('DROP TABLE {name}')\n"
        )
        previous = name
    configuration = tmp_path / "alembic.ini"
    configuration.write_text(
        "[alembic]\nscript_location = vps_bdd:migrations\n"
        f"path_separator = os\nversion_locations = {versions}\n"
    )

    def run(*arguments: str) -> None:
        command = ("--config", str(configuration), *arguments)
        finish(alembic(*command, DATABASE_URL=empty_database_url))

    if before != "base":
        run("upgrade", before)
    run("upgrade", "second")
    run("downgrade", "second")
    assert tables(empty_database_url) == ["alembic_version", "first", "second"]


def test_a_session_commits_at_the_end_or_not_at_all(database_url: str) -> None:
    sessions = create_sessions(create_engine({"DATABASE_URL": database_url}))
    with sessions.begin() as session:
        session.execute(text("CREATE TABLE kept (value integer)"))
    with pytest.raises(ZeroDivisionError), sessions.begin() as session:
        session.execute(text("INSERT INTO kept VALUES (1)"))
        raise ZeroDivisionError

    with sessions() as session:
        assert session.scalars(text("SELECT value FROM kept")).all() == []


class Tls:
    """A PostgreSQL that knows its clients by the name of their certificate, as the cluster's."""

    def __init__(self, server: Any, directory: Path) -> None:
        self.server = server
        self.directory = directory
        self.authority = trustme.CA()
        self.trust(self.authority)
        self.write("server", self.authority.issue_cert("localhost"))
        self.authority.cert_pem.write_to_path(directory / "ca.crt")
        (server.data / "pg_hba.conf").write_text(
            "hostnossl all postgres 127.0.0.1/32 trust\n"
            "hostssl vps vps all cert map=application\n"
            "host all all all reject\n"
        )
        (server.data / "pg_ident.conf").write_text("application bdd.vps.svc vps\n")
        server.start(
            "ssl=on",
            "ssl_min_protocol_version=TLSv1.3",
            f"ssl_cert_file={directory / 'server.crt'}",
            f"ssl_key_file={directory / 'server.key'}",
            f"ssl_ca_file={directory / 'clients.crt'}",
        )
        server.execute("CREATE ROLE vps LOGIN", "CREATE DATABASE vps OWNER vps")

    def trust(self, authority: trustme.CA) -> None:
        """The authority of the clients that the server accepts."""
        authority.cert_pem.write_to_path(self.directory / "clients.crt")

    def write(self, name: str, issued: trustme.LeafCert) -> None:
        issued.cert_chain_pems[0].write_to_path(self.directory / f"{name}.crt")
        key = self.directory / f"{name}.key"
        issued.private_key_pem.write_to_path(key)
        # Neither the server nor the clients take a key that others can read.
        key.chmod(0o600)

    def client(
        self, name: str, authority: trustme.CA | None = None, host: str = "localhost"
    ) -> dict[str, str]:
        """The variables of a client with a certificate of this name."""
        issued = (authority or self.authority).issue_cert(name, common_name=name)
        self.write("client", issued)
        return {
            "DATABASE_URL": f"postgresql://vps@{host}:{self.server.port}/vps",
            "DATABASE_TLS_CA_FILE": str(self.directory / "ca.crt"),
            "DATABASE_TLS_CERT_FILE": str(self.directory / "client.crt"),
            "DATABASE_TLS_KEY_FILE": str(self.directory / "client.key"),
        }


@pytest.fixture
def tls(postgresql: Any, tmp_path: Path) -> Any:
    server = type(postgresql)(tmp_path)
    try:
        yield Tls(server, tmp_path)
    finally:
        server.stop()


def answers(engine: Engine) -> bool:
    with create_sessions(engine)() as session:
        return (
            session.scalar(
                text("SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()")
            )
            is True
        )


def connects_again(tls: Tls, engine: Engine) -> bool:
    """Whether the engine gets a new connection once the server closed the others."""
    tls.server.execute(
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = 'vps'"
    )
    try:
        return answers(engine)
    except OperationalError:
        return False


def test_the_migrations_run_with_mutual_tls(alembic: Alembic, tls: Tls) -> None:
    finish(alembic("upgrade", "head", **tls.client("bdd.vps.svc")))


@pytest.mark.parametrize(
    ("client", "message"),
    [
        ({"name": "stranger.vps.svc"}, "certificate authentication failed"),
        ({"name": "bdd.vps.svc", "host": "127.0.0.1"}, "does not match host name"),
        ({"name": "bdd.vps.svc", "authority": trustme.CA()}, "unknown ca"),
    ],
    ids=["another client", "another server", "another authority"],
)
def test_the_client_and_the_server_check_each_other(
    tls: Tls, client: dict[str, Any], message: str
) -> None:
    with pytest.raises(OperationalError, match=message):
        answers(create_engine(tls.client(**client)))


def test_a_renewed_certificate_is_used_without_a_restart(tls: Tls) -> None:
    """The server stops trusting the first certificate: only the new one connects again."""
    engine = create_engine(tls.client("bdd.vps.svc"))
    assert answers(engine)

    renewed = trustme.CA()
    tls.trust(renewed)
    tls.server.execute("SELECT pg_reload_conf()")
    deadline = time.monotonic() + 30
    # The server reads its files a little later.
    while connects_again(tls, engine):
        assert time.monotonic() < deadline, "the first certificate is still accepted"
    tls.client("bdd.vps.svc", renewed)
    assert answers(engine)
