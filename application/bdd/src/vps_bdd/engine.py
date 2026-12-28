# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""How the services connect to PostgreSQL."""

from collections.abc import Mapping

import sqlalchemy
from sqlalchemy import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

DEFAULT_URL = "postgresql://vps@127.0.0.1:5432/vps"


def tls_options(environment: Mapping[str, str]) -> dict[str, str]:
    """How to connect with mutual TLS, nothing without the DATABASE_TLS_* files.

    The certificate and the name of the server are checked against DATABASE_TLS_CA_FILE.
    DATABASE_TLS_CERT_FILE and DATABASE_TLS_KEY_FILE identify the client, which needs no
    password. The files are read at each new connection, so renewed ones need no restart.
    """
    names = {
        "sslrootcert": "DATABASE_TLS_CA_FILE",
        "sslcert": "DATABASE_TLS_CERT_FILE",
        "sslkey": "DATABASE_TLS_KEY_FILE",
    }
    files = {option: environment.get(name) or "" for option, name in names.items()}
    if not any(files.values()):
        return {}
    if not all(files.values()):
        raise ValueError(f"{', '.join(names.values())} go together")
    return {"sslmode": "verify-full", "ssl_min_protocol_version": "TLSv1.3", **files}


# The server only takes 30 connections, for all of its clients.
CONNECTIONS = 5


def create_engine(
    environment: Mapping[str, str], connections: int = CONNECTIONS
) -> Engine:
    """The engine for the PostgreSQL of DATABASE_URL, a local one by default.

    It connects when a session needs it, not before.
    """
    url = make_url(environment.get("DATABASE_URL") or DEFAULT_URL)
    if url.get_backend_name() != "postgresql":
        raise ValueError("DATABASE_URL must start with postgresql://")
    return sqlalchemy.create_engine(
        url.set(drivername="postgresql+psycopg"),
        connect_args={
            "connect_timeout": 5,
            # Milliseconds without an answer before a connection is given up.
            "tcp_user_timeout": 10000,
            **tls_options(environment),
        },
        pool_size=connections,
        max_overflow=0,
        pool_timeout=5,
        # Connections that the server closed are replaced, and none gets old.
        pool_pre_ping=True,
        pool_recycle=1800,
    )


def create_sessions(engine: Engine) -> sessionmaker[Session]:
    """Makes the sessions: `with sessions.begin() as session:` commits at the end."""
    return sessionmaker(engine)


# Try which tests this file starts.
