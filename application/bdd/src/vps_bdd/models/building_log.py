# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The log of a co-owned building: what happened to it, and how its expenses were shared."""

from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vps_bdd.base import Base

Json = dict[str, Any]


class Building(Base):
    """A building. Whoever has one of its links opens it; only their hashes are here."""

    __tablename__ = "building_log_building"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(80))
    example: Mapped[bool]
    editor_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    # The link that only lets read, when there is one.
    reader_hash: Mapped[bytes | None] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The last day when it was opened.
    used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # [{"id", "name"}], in the order that settles the last cents.
    lots: Mapped[list[Json]] = mapped_column(JSONB)
    # [{"id", "name", "total", "shares": [one for each lot]}]
    keys: Mapped[list[Json]] = mapped_column(JSONB)
    # The next number of a lot or of a key: one that was removed is never given again.
    next_id: Mapped[int]


class Entry(Base):
    """A line of the log: works, a contract, a check that comes back, or an event."""

    __tablename__ = "building_log_entry"
    __table_args__ = (
        CheckConstraint("kind IN ('work', 'contract', 'check', 'event')", name="kind"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    building_id: Mapped[UUID] = mapped_column(
        ForeignKey("building_log_building.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(10))
    # The api checks what each kind holds.
    details: Mapped[Json] = mapped_column(JSONB)


class Expense(Base):
    """An expense or a refund, with the shares of the day when it was written.

    A later change of the lots does not change what was already shared.
    """

    __tablename__ = "building_log_expense"
    __table_args__ = (
        CheckConstraint("cents <> 0", name="not_zero"),
        Index(None, "building_id", "spent_on"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    building_id: Mapped[UUID] = mapped_column(
        ForeignKey("building_log_building.id", ondelete="CASCADE")
    )
    spent_on: Mapped[date]
    label: Mapped[str] = mapped_column(String(120))
    company: Mapped[str] = mapped_column(String(120))
    # Where the paper is.
    paper: Mapped[str] = mapped_column(String(120))
    part: Mapped[str] = mapped_column(String(20))
    cents: Mapped[int] = mapped_column(BigInteger)
    key_name: Mapped[str] = mapped_column(String(80))
    # [{"lot", "name", "share", "cents"}]: the parts add up to the cents of the expense.
    parts: Mapped[list[Json]] = mapped_column(JSONB, deferred=True)
