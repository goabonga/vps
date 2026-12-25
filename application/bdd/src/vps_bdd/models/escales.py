# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Upgrade routes: the stacks that people save, and the releases that the worker sees."""

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import DateTime, LargeBinary, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vps_bdd.base import Base

# How long a stack that nobody opens is kept: the api hides it after that, and the worker
# deletes it.
STACK_KEPT = timedelta(days=180)


class EscalesStack(Base):
    """A saved stack. Whoever knows its secret may read, change and delete it.

    Nobody can tell whose it is: it has no name and no address, and the secret itself is not
    kept.
    """

    __tablename__ = "escales_stack"

    # The SHA-256 of the secret of its link.
    secret_hash: Mapped[bytes] = mapped_column(LargeBinary(32), primary_key=True)
    # Images, tags and versions, as the api checked them.
    services: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    # The ids of the tasks that are done.
    done: Mapped[list[str]] = mapped_column(JSONB)
    # When somebody last opened or changed it: see STACK_KEPT.
    used_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class EscalesFeed(Base):
    """What the worker found the last time it looked for the releases of an application."""

    __tablename__ = "escales_feed"

    application: Mapped[str] = mapped_column(String(60), primary_key=True)
    # The newest version of each line.
    latest: Mapped[list[str]] = mapped_column(JSONB)
    # Lets the source answer that nothing changed.
    etag: Mapped[str | None] = mapped_column(String(200))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
