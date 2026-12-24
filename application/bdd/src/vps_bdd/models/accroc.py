# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The tables of accroc: what a team uses of the APIs of others, and what changed in them."""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vps_bdd.base import Base


class Space(Base):
    """What a private link opens. The link itself is not kept, only its hash."""

    __tablename__ = "accroc_space"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    secret_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    name: Mapped[str] = mapped_column(String(80))
    # An example only lives for a day.
    demo: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Pushed back each time that the space is used.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Api(Base):
    """An API that the team depends on."""

    __tablename__ = "accroc_api"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    space_id: Mapped[UUID] = mapped_column(
        ForeignKey(Space.id, ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    # The secret of a pipeline, which can only send a description of this API.
    push_hash: Mapped[bytes | None] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Description(Base):
    """An OpenAPI description, without its prose nor its examples, compressed."""

    __tablename__ = "accroc_description"
    __table_args__ = (
        UniqueConstraint("api_id", "role"),
        CheckConstraint("role IN ('reference', 'candidate')", name="role"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    api_id: Mapped[UUID] = mapped_column(ForeignKey(Api.id, ondelete="CASCADE"))
    # The one that the code of the team was written for, or the last one that arrived.
    role: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(120))
    version: Mapped[str] = mapped_column(String(120))
    digest: Mapped[str] = mapped_column(String(64))
    operations: Mapped[int]
    size: Mapped[int]
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Use(Base):
    """What the team uses of one operation: names of fields, never what was in them."""

    __tablename__ = "accroc_use"

    api_id: Mapped[UUID] = mapped_column(
        ForeignKey(Api.id, ondelete="CASCADE"), primary_key=True
    )
    # Their order on the page.
    position: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    method: Mapped[str] = mapped_column(String(20))
    path: Mapped[str] = mapped_column(String(500))
    sends: Mapped[list[str]] = mapped_column(JSONB)
    reads: Mapped[list[str]] = mapped_column(JSONB)
    # The values that it sends, among the ones that the description lists.
    sent_values: Mapped[dict[str, list[Any]]] = mapped_column(JSONB)


class Report(Base):
    """What a description did to the team, on the day that it arrived."""

    __tablename__ = "accroc_report"
    __table_args__ = (
        CheckConstraint(
            "verdict IN ('breaks', 'check', 'quiet', 'same')", name="verdict"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    api_id: Mapped[UUID] = mapped_column(
        ForeignKey(Api.id, ondelete="CASCADE"), index=True
    )
    verdict: Mapped[str] = mapped_column(String(10))
    breaks: Mapped[int]
    checks: Mapped[int]
    old_version: Mapped[str] = mapped_column(String(120))
    new_version: Mapped[str] = mapped_column(String(120))
    content: Mapped[dict[str, Any]] = mapped_column(JSONB, deferred=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
