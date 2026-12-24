# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Runs the migrations. Alembic loads this file for each of its commands."""

import importlib
import logging
import os
import pkgutil

from alembic import context
from sqlalchemy import text

from vps_bdd import models
from vps_bdd.base import Base
from vps_bdd.engine import create_engine

# Any number, always the same.
LOCK = 8_227_746


def run() -> None:
    """In one transaction: a migration that fails leaves the database as it was."""
    for module in pkgutil.iter_modules(models.__path__):
        importlib.import_module(f"{models.__name__}.{module.name}")
    with create_engine(os.environ).connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=Base.metadata,
            compare_server_default=True,
        )
        with context.begin_transaction():
            # Two runs at the same time wait for each other.
            connection.execute(text(f"SELECT pg_advisory_xact_lock({LOCK})"))
            # The services wait behind a migration that waits for a table: it gives up first.
            connection.execute(text("SET LOCAL lock_timeout = '5s'"))
            context.run_migrations()


logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
run()
