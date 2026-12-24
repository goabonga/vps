# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Chevetre: the solutions, the accounts that download them, and what Stripe says they paid.

Of a person, only the address is kept. No card, name nor postal address: Stripe has them. The
secrets (links, sessions, tokens) are kept as their SHA-256, so the database opens nothing.
"""

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vps_bdd.base import Base


def now() -> datetime:
    return datetime.now(UTC)


Moment = DateTime(timezone=True)
# A SHA-256, in hexadecimal.
Digest = String(64)


class Account(Base):
    __tablename__ = "chevetre_account"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    created_at: Mapped[datetime] = mapped_column(Moment, default=now)
    # The last time that it signed in.
    seen_at: Mapped[datetime] = mapped_column(Moment, default=now, index=True)
    stripe_customer_id: Mapped[str | None] = mapped_column(String(255), unique=True)


class Link(Base):
    """A link sent by email, which signs in once."""

    __tablename__ = "chevetre_link"

    token_hash: Mapped[str] = mapped_column(Digest, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    created_at: Mapped[datetime] = mapped_column(Moment, default=now, index=True)
    expires_at: Mapped[datetime] = mapped_column(Moment)
    used_at: Mapped[datetime | None] = mapped_column(Moment)


class SignedIn(Base):
    """A browser that is signed in."""

    __tablename__ = "chevetre_session"

    token_hash: Mapped[str] = mapped_column(Digest, primary_key=True)
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey(Account.id, ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(Moment, default=now)
    expires_at: Mapped[datetime] = mapped_column(Moment, index=True)


class Token(Base):
    """What a script or a pipeline downloads with, until it is revoked."""

    __tablename__ = "chevetre_token"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey(Account.id, ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(60))
    token_hash: Mapped[str] = mapped_column(Digest, unique=True)
    created_at: Mapped[datetime] = mapped_column(Moment, default=now)
    expires_at: Mapped[datetime] = mapped_column(Moment)
    used_on: Mapped[date | None]


class Order(Base):
    """What a customer agreed to before paying, and since: the proof of the contract."""

    __tablename__ = "chevetre_order"
    __table_args__ = (
        CheckConstraint("period IN ('month', 'year')", name="period"),
        CheckConstraint("amount > 0", name="amount"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey(Account.id, ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(Moment, default=now)
    # Which of the plans. Empty when only one thing is sold.
    plan: Mapped[str] = mapped_column(String(40), server_default="", default="")
    period: Mapped[str] = mapped_column(String(5))
    # The price that the page showed, in hundredths.
    amount: Mapped[int]
    currency: Mapped[str] = mapped_column(String(3))
    terms_version: Mapped[str] = mapped_column(String(40))
    as_business: Mapped[bool]
    stripe_session_id: Mapped[str | None] = mapped_column(String(255))
    stripe_subscription_id: Mapped[str | None] = mapped_column(String(255), unique=True)
    # When it asked for the files at once, and so gave up the right to withdraw.
    delivery_asked_at: Mapped[datetime | None] = mapped_column(Moment)
    withdrawn_at: Mapped[datetime | None] = mapped_column(Moment)


class Subscription(Base):
    """The last state that was read from Stripe: a copy, never a source."""

    __tablename__ = "chevetre_subscription"

    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey(Account.id, ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(30))
    # The price of Stripe that is paid now: the customer may change it. It tells the plan.
    price_id: Mapped[str] = mapped_column(String(255), server_default="", default="")
    period: Mapped[str] = mapped_column(String(5))
    started_at: Mapped[datetime] = mapped_column(Moment)
    period_start: Mapped[datetime] = mapped_column(Moment)
    period_end: Mapped[datetime] = mapped_column(Moment)
    # When it stops, once cancelled.
    ends_at: Mapped[datetime | None] = mapped_column(Moment)
    # Since when a payment is missing.
    unpaid_since: Mapped[datetime | None] = mapped_column(Moment)
    # Why the current period opens nothing: "refund" or "dispute".
    blocked: Mapped[str | None] = mapped_column(String(10))
    synced_at: Mapped[datetime] = mapped_column(Moment)


class Event(Base):
    """An event of Stripe that was handled: it may be sent again."""

    __tablename__ = "chevetre_event"

    id: Mapped[str] = mapped_column(String(255), primary_key=True)
    type: Mapped[str] = mapped_column(String(100))
    received_at: Mapped[datetime] = mapped_column(Moment, default=now, index=True)


class Solution(Base):
    """What its last published version says of it."""

    __tablename__ = "chevetre_solution"

    slug: Mapped[str] = mapped_column(String(40), primary_key=True)
    title: Mapped[str] = mapped_column(String(80))
    summary: Mapped[str] = mapped_column(String(400))
    # A sample that anybody downloads.
    free: Mapped[bool]
    license: Mapped[str] = mapped_column(String(80))
    contents: Mapped[list[str]] = mapped_column(ARRAY(Text))
    requirements: Mapped[list[str]] = mapped_column(ARRAY(Text))


class Version(Base):
    """A package that was published. It never changes: an update is another version."""

    __tablename__ = "chevetre_version"
    __table_args__ = (UniqueConstraint("solution_slug", "major", "minor", "patch"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    solution_slug: Mapped[str] = mapped_column(ForeignKey(Solution.slug))
    major: Mapped[int]
    minor: Mapped[int]
    patch: Mapped[int]
    published_at: Mapped[datetime] = mapped_column(Moment, default=now)
    changelog: Mapped[str] = mapped_column(Text)
    # [{"slug": ..., "title": ..., "text": ...}], in the order of the reading.
    docs: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    files: Mapped[list[str]] = mapped_column(ARRAY(Text))
    size: Mapped[int] = mapped_column(BigInteger)
    # Also the name of the package in the store.
    sha256: Mapped[str] = mapped_column(Digest)
    signature: Mapped[str] = mapped_column(Text)

    @property
    def number(self) -> str:
        return f"{self.major}.{self.minor}.{self.patch}"


class Download(Base):
    """An address given to an account for one package, then the record of its delivery."""

    __tablename__ = "chevetre_download"
    __table_args__ = (Index(None, "account_id", "delivered_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(ForeignKey(Account.id, ondelete="CASCADE"))
    version_id: Mapped[UUID] = mapped_column(ForeignKey(Version.id))
    created_at: Mapped[datetime] = mapped_column(Moment, default=now)
    # Of the address. None once it was used, or when a token asked for the file.
    token_hash: Mapped[str | None] = mapped_column(Digest, unique=True)
    expires_at: Mapped[datetime | None] = mapped_column(Moment)
    delivered_at: Mapped[datetime | None] = mapped_column(Moment)
    # "page" or "token".
    via: Mapped[str] = mapped_column(String(5))
