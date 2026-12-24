# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Recto Verso: the logbook of an invoicing tool.

It keeps which faults came back, and never what was in an invoice: no name, no number, no
amount, not even the name of the file.
"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, LargeBinary, String, func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from vps_bdd.base import Base

Moment = DateTime(timezone=True)


class Log(Base):
    """What a secret link opens. Only the hash of the secret is kept."""

    __tablename__ = "recto_log"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    # The tool that is followed, as its owner names it.
    name: Mapped[str] = mapped_column(String(80))
    secret_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = mapped_column(Moment, server_default=func.now())
    # An unused one is deleted.
    used_at: Mapped[datetime] = mapped_column(
        Moment, server_default=func.now(), index=True
    )


class Check(Base):
    """One invoice that was read: the codes of its faults, and nothing of it."""

    __tablename__ = "recto_check"
    __table_args__ = (Index(None, "log_id", "checked_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    log_id: Mapped[UUID] = mapped_column(ForeignKey(Log.id, ondelete="CASCADE"))
    checked_at: Mapped[datetime] = mapped_column(Moment, server_default=func.now())
    # The version of the tool, when it is told.
    version: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(10))
    errors: Mapped[list[str]] = mapped_column(ARRAY(String(20)))
    warnings: Mapped[list[str]] = mapped_column(ARRAY(String(20)))
