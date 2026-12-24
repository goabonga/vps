# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the package: its settings and its migrations, without a server."""

from importlib.metadata import version
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import CheckConstraint, Column, ForeignKey, Integer, MetaData, Table

from vps_bdd import __version__
from vps_bdd.base import Base
from vps_bdd.engine import create_engine, tls_options

FILES = {
    "DATABASE_TLS_CA_FILE": "/tls/ca.crt",
    "DATABASE_TLS_CERT_FILE": "/tls/tls.crt",
    "DATABASE_TLS_KEY_FILE": "/tls/tls.key",
}


def test_version_is_the_one_of_the_package_metadata() -> None:
    assert __version__ == version("vps-bdd")


def test_a_local_postgresql_is_the_default() -> None:
    url = create_engine({}).url

    assert url.render_as_string() == "postgresql+psycopg://vps@127.0.0.1:5432/vps"
    assert tls_options({}) == {}


def test_only_postgresql_is_accepted() -> None:
    with pytest.raises(ValueError, match="postgresql://"):
        create_engine({"DATABASE_URL": "sqlite://"})


def test_mutual_tls_checks_the_server_and_gives_a_certificate() -> None:
    assert tls_options(FILES) == {
        "sslmode": "verify-full",
        "ssl_min_protocol_version": "TLSv1.3",
        "sslrootcert": "/tls/ca.crt",
        "sslcert": "/tls/tls.crt",
        "sslkey": "/tls/tls.key",
    }


@pytest.mark.parametrize("missing", FILES)
def test_the_files_go_together(missing: str) -> None:
    files = {name: path for name, path in FILES.items() if name != missing}

    with pytest.raises(ValueError, match="go together"):
        tls_options(files)


def test_the_constraints_have_known_names() -> None:
    metadata = MetaData(naming_convention=Base.metadata.naming_convention)
    Table("page", metadata, Column("id", Integer, primary_key=True))
    link = Table(
        "link",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("page_id", ForeignKey("page.id"), unique=True),
        CheckConstraint("id > 0", name="positive"),
    )

    assert {str(constraint.name) for constraint in link.constraints} == {
        "pk_link",
        "uq_link_page_id",
        "ck_link_positive",
        "fk_link_page_id_page",
    }


def test_the_migrations_have_one_head() -> None:
    """Two branches that each add a migration: the last one merged must follow the other."""
    configuration = Config(Path(__file__).resolve().parents[2] / "alembic.ini")

    assert len(ScriptDirectory.from_config(configuration).get_heads()) == 1
