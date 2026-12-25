# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Remise: equipment that is lent by quantity, "80 chairs and 2 tents from Friday to Monday".

What is taken comes from two tables. A line of a loan is a promise: the trigger of its migration
refuses it when the item has not enough left on one of its days, whoever else is asking at the
same time. A hold is a fact (dirty, broken, missing): a fact is never refused, and may leave less
than what was promised. The view remise_taken puts both together.

Nothing says that equipment is back but its return: what is late stays taken, without an end.
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vps_bdd.base import Base

Moment = DateTime(timezone=True)

# The name of the refusal of the trigger, as a constraint has one.
PROMISE = "remise_promise"


class Shed(Base):
    """What a private link opens. Only the hash of its secret is kept."""

    __tablename__ = "remise_shed"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(80))
    key_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    example: Mapped[bool] = mapped_column(server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(Moment, server_default=func.now())
    # An unused shed is deleted.
    used_on: Mapped[date] = mapped_column(
        server_default=text("CURRENT_DATE"), index=True
    )


class Item(Base):
    """A kind of equipment, counted and not told apart: folding chairs."""

    __tablename__ = "remise_item"
    __table_args__ = (
        UniqueConstraint("shed_id", "name"),
        CheckConstraint("stock >= 0", name="stock"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    shed_id: Mapped[UUID] = mapped_column(ForeignKey(Shed.id, ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(80))
    # How many there are, wherever they are and in whatever state.
    stock: Mapped[int]
    # Written by the trigger for each promise: the promises of an item wait for each other.
    promises: Mapped[int] = mapped_column(server_default=text("0"))


class Crate(Base):
    """What carries a printed QR code. Its secret only opens the signature of a loan."""

    __tablename__ = "remise_crate"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    item_id: Mapped[UUID] = mapped_column(
        ForeignKey(Item.id, ondelete="CASCADE"), index=True
    )
    label: Mapped[str] = mapped_column(String(40))
    tag_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)


class Loan(Base):
    """A promise to a borrower. Both days are included."""

    __tablename__ = "remise_loan"
    __table_args__ = (
        # The lines follow the days of their loan.
        UniqueConstraint("id", "first_day", "last_day"),
        CheckConstraint("first_day <= last_day", name="days"),
    )

    # Chosen by the client: a request sent twice makes one loan.
    id: Mapped[UUID] = mapped_column(primary_key=True)
    shed_id: Mapped[UUID] = mapped_column(
        ForeignKey(Shed.id, ondelete="CASCADE"), index=True
    )
    borrower: Mapped[str] = mapped_column(String(80))
    # Who to call. Erased some time after the return.
    contact: Mapped[str] = mapped_column(String(60), server_default="")
    phone: Mapped[str] = mapped_column(String(24), server_default="")
    first_day: Mapped[date]
    last_day: Mapped[date]
    created_at: Mapped[datetime] = mapped_column(Moment, server_default=func.now())
    went_at: Mapped[datetime | None] = mapped_column(Moment)
    # Everything is back, or it was cancelled before it went.
    closed_at: Mapped[datetime | None] = mapped_column(Moment)


class Line(Base):
    """How many of an item a loan takes, and what came back."""

    __tablename__ = "remise_line"
    __table_args__ = (
        ForeignKeyConstraint(
            ["loan_id", "first_day", "last_day"],
            [Loan.id, Loan.first_day, Loan.last_day],
            onupdate="CASCADE",
            ondelete="CASCADE",
            name="fk_remise_line_loan",
        ),
        UniqueConstraint("loan_id", "item_id"),
        CheckConstraint("asked > 0", name="asked"),
        CheckConstraint(
            "held >= 0 AND good >= 0 AND dirty >= 0 AND broken >= 0 AND missing >= 0",
            name="counts",
        ),
        CheckConstraint(
            "CASE WHEN went IS NULL THEN held IN (0, asked)"
            " ELSE held = went - good - dirty - broken - missing END",
            name="held",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    loan_id: Mapped[UUID]
    # An item that was lent cannot go away alone. Checked at the end, once a shed that is
    # deleted took its loans with it.
    item_id: Mapped[UUID] = mapped_column(
        ForeignKey(Item.id, deferrable=True, initially="DEFERRED"), index=True
    )
    first_day: Mapped[date]
    last_day: Mapped[date]
    asked: Mapped[int]
    # What the loan takes from the stock now: promised, then out.
    held: Mapped[int]
    # How many really went. Null before.
    went: Mapped[int | None]
    good: Mapped[int] = mapped_column(server_default=text("0"))
    dirty: Mapped[int] = mapped_column(server_default=text("0"))
    broken: Mapped[int] = mapped_column(server_default=text("0"))
    missing: Mapped[int] = mapped_column(server_default=text("0"))


class Hold(Base):
    """Equipment that cannot be lent for now: being cleaned, broken, missing."""

    __tablename__ = "remise_hold"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("reason IN ('dirty', 'broken', 'missing')", name="reason"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    item_id: Mapped[UUID] = mapped_column(
        ForeignKey(Item.id, ondelete="CASCADE"), index=True
    )
    loan_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(Loan.id, ondelete="SET NULL"), index=True
    )
    quantity: Mapped[int]
    reason: Mapped[str] = mapped_column(String(10))
    since: Mapped[date]
    # When it should be ready. After this day, it is held until somebody says that it is.
    until: Mapped[date | None]
    note: Mapped[str] = mapped_column(String(200), server_default="")


class Handover(Base):
    """What was counted at the departure or at a return, and who signed it."""

    __tablename__ = "remise_handover"
    __table_args__ = (CheckConstraint("kind IN ('departure', 'return')", name="kind"),)

    # Chosen by the client: a return sent twice is counted once.
    id: Mapped[UUID] = mapped_column(primary_key=True)
    loan_id: Mapped[UUID] = mapped_column(
        ForeignKey(Loan.id, ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(10))
    # Never written again: what is signed is what was read.
    lines: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    note: Mapped[str] = mapped_column(String(300), server_default="")
    done_at: Mapped[datetime] = mapped_column(Moment, server_default=func.now())
    # Until then, the QR code of a crate opens the signature.
    open_until: Mapped[datetime] = mapped_column(Moment)
    signed_at: Mapped[datetime | None] = mapped_column(Moment)
    signer: Mapped[str] = mapped_column(String(60), server_default="")
    # "crate": on the phone of the borrower. "counter": on the one of the keeper.
    signed_on: Mapped[str] = mapped_column(String(10), server_default="")
    remark: Mapped[str] = mapped_column(String(300), server_default="")
