# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Veillée: the public notices that are open, and the private spaces that sort them.

The worker writes the notices, the api reads them. What a space keeps is the description of a
firm and its choices, behind a link of which only the hash is here.
"""

from datetime import date, datetime
from typing import Any, NotRequired, TypedDict

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vps_bdd.base import Base


class Place(TypedDict):
    """Where, as the notice says it, and the postal code found in it."""

    text: str
    postcode: str | None


class Lot(TypedDict):
    """A part of a contract that a firm may answer alone."""

    number: str
    title: str
    text: str
    cpv: list[str]
    place: Place
    # In euros without tax, when the buyer publishes it.
    amount: int | None
    months: int | None


class Content(TypedDict):
    """What is kept of a notice: never the name nor the address of a person."""

    text: str
    cpv: list[str]
    place: Place
    buyer: Place
    amount: int | None
    months: int | None
    # Whether the notice says that there are lots. They may still be missing from it.
    split: bool
    lots: list[Lot]
    restricted: bool
    reserved: bool
    framework: bool
    # Sentences of the notice, as they were written.
    capacity: list[str]
    criteria: str
    visit: str
    documents: str


class Correction(TypedDict):
    """A later notice that changes this one."""

    notice: str
    published: str
    text: str
    # The last date that its text gives: it may be a new deadline.
    latest: NotRequired[str]


class VeilleeNotice(Base):
    """A call for tenders of the BOAMP that is open, or was until recently."""

    __tablename__ = "veillee_notice"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    published: Mapped[date] = mapped_column(Date)
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    title: Mapped[str] = mapped_column(Text)
    buyer: Mapped[str] = mapped_column(Text)
    departments: Mapped[list[str]] = mapped_column(ARRAY(String(3)))
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    corrections: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default="[]"
    )
    # The notice that cancelled, awarded or replaced it.
    closed_by: Mapped[str | None] = mapped_column(String(16))
    read_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (
        Index("ix_veillee_notice_departments", "departments", postgresql_using="gin"),
    )


class VeilleeReading(Base):
    """The last reading of the BOAMP: one row, so that the page tells how old its data is."""

    __tablename__ = "veillee_reading"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    tried_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The publication date up to which every notice was read.
    read_until: Mapped[date | None] = mapped_column(Date)
    problem: Mapped[str] = mapped_column(Text, server_default="")

    __table_args__ = (CheckConstraint("id = 1", name="alone"),)


class VeilleeSpace(Base):
    """What somebody keeps behind a private link."""

    __tablename__ = "veillee_space"

    id: Mapped[int] = mapped_column(primary_key=True)
    key_hash: Mapped[bytes] = mapped_column(LargeBinary(32), unique=True)
    profile: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # The last day it was opened: it is deleted a while after.
    seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    # What was read after this is new.
    new_since: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class VeilleeChoice(Base):
    """What was decided about a notice."""

    __tablename__ = "veillee_choice"

    space_id: Mapped[int] = mapped_column(
        ForeignKey("veillee_space.id", ondelete="CASCADE"), primary_key=True
    )
    notice_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    choice: Mapped[str] = mapped_column(String(4))
    chosen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    __table_args__ = (CheckConstraint("choice IN ('go', 'no')", name="known"),)
