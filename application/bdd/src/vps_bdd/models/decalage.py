# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Décalage: the colours of the Tempo days, and the summaries that people keep.

The load curve of a house stays in the browser: it is never written here. A summary only holds
its energy added up by month and by tariff period.
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, LargeBinary, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vps_bdd.base import Base


class TempoDay(Base):
    """The colour of a day, which starts at 6:00."""

    __tablename__ = "decalage_tempo_day"
    __table_args__ = (
        CheckConstraint("colour IN ('blue', 'white', 'red')", name="colour"),
    )

    day: Mapped[date] = mapped_column(primary_key=True)
    colour: Mapped[str] = mapped_column(String(5))


class Summary(Base):
    """What a secret link opens. Only the hash of the secret is kept."""

    __tablename__ = "decalage_summary"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    secret_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # It can no longer be read from this day, and is deleted.
    expires_on: Mapped[date] = mapped_column(index=True)
