# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""Carafe: a copy of what the public service answered, so that it is asked once for everybody.

There is nothing about who reads: no account, no address, no history.
"""

from datetime import date, datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vps_bdd.base import Base

Moment = DateTime(timezone=True)


class CarafeCopy(Base):
    """What was made of the answers about a town or a network."""

    __tablename__ = "carafe_copy"
    __table_args__ = (
        CheckConstraint("state IN ('pending', 'ready', 'failed')", name="state"),
    )

    # "town:35238" or "network:035004230".
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    # Of the last question. The body stays the one of the last answer.
    state: Mapped[str] = mapped_column(String(10))
    # When it was asked, then when it last went on: one that stops for long is asked again.
    moved_at: Mapped[datetime] = mapped_column(Moment, server_default=func.now())
    # How many results were read, and how many there are.
    done: Mapped[int] = mapped_column(server_default=text("0"))
    total: Mapped[int] = mapped_column(server_default=text("0"))
    # The version of the code that made the body.
    reading: Mapped[int] = mapped_column(server_default=text("0"))
    fetched_at: Mapped[datetime | None] = mapped_column(Moment)
    # The day of the last reader. The oldest copies are deleted.
    used_on: Mapped[date] = mapped_column(
        server_default=func.current_date(), index=True
    )
    # None when the service publishes nothing about it.
    body: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
