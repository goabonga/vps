# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Sillage: the versions shipped to customers, their components, and what became of them.

The components and the advisories are shared by every space: a package is asked once to OSV,
whoever uses it. What belongs to a space goes away with it.
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vps_bdd.base import Base

Moment = DateTime(timezone=True)


class Space(Base):
    """What a secret link opens. Only the hash of the secret is kept."""

    __tablename__ = "sillage_space"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(80))
    secret_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = mapped_column(Moment, server_default=func.now())
    # Rounded to the day. An unused space is deleted.
    used_at: Mapped[datetime] = mapped_column(
        Moment, server_default=func.now(), index=True
    )


class Product(Base):
    __tablename__ = "sillage_product"
    __table_args__ = (UniqueConstraint("space_id", "name"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    space_id: Mapped[UUID] = mapped_column(ForeignKey(Space.id, ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(80))
    # The packages whose name starts so never leave the server.
    private_prefixes: Mapped[list[str]] = mapped_column(ARRAY(String(100)))
    demo: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(Moment, server_default=func.now())


class Token(Base):
    """Lets a pipeline send the components of one product, and nothing else."""

    __tablename__ = "sillage_token"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    product_id: Mapped[UUID] = mapped_column(
        ForeignKey(Product.id, ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    secret_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = mapped_column(Moment, server_default=func.now())
    used_at: Mapped[datetime | None] = mapped_column(Moment)


class Version(Base):
    """A version that customers have, with what was read in its SBOM."""

    __tablename__ = "sillage_version"
    __table_args__ = (
        UniqueConstraint("product_id", "name"),
        Index(
            "ix_sillage_version_check_requested_at",
            "check_requested_at",
            postgresql_where=text("check_requested_at IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    product_id: Mapped[UUID] = mapped_column(ForeignKey(Product.id, ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(64))
    shipped_on: Mapped[date]
    supported_until: Mapped[date | None]
    customers: Mapped[int | None]
    format: Mapped[str] = mapped_column(String(40))
    digest: Mapped[str] = mapped_column(String(64))
    component_count: Mapped[int]
    # The components that cannot be checked: [name, version, reason].
    skipped: Mapped[list[list[str]]] = mapped_column(JSONB)
    uploaded_at: Mapped[datetime] = mapped_column(Moment, server_default=func.now())
    # What is found later than the first check is news.
    first_checked_at: Mapped[datetime | None] = mapped_column(Moment)
    check_requested_at: Mapped[datetime | None] = mapped_column(Moment)


class Component(Base):
    """A package in one version, which OSV knows by its package URL."""

    __tablename__ = "sillage_component"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    purl: Mapped[str] = mapped_column(String(1600), unique=True)
    ecosystem: Mapped[str] = mapped_column(String(20))
    package: Mapped[str] = mapped_column(String(512))
    version: Mapped[str] = mapped_column(String(512))
    checked_at: Mapped[datetime | None] = mapped_column(Moment, index=True)
    # OSV does not understand its package URL.
    refused: Mapped[bool] = mapped_column(server_default=text("false"))


class VersionComponent(Base):
    __tablename__ = "sillage_version_component"

    version_id: Mapped[UUID] = mapped_column(
        ForeignKey(Version.id, ondelete="CASCADE"), primary_key=True
    )
    component_id: Mapped[int] = mapped_column(
        ForeignKey(Component.id), primary_key=True, index=True
    )


class Advisory(Base):
    """What is kept of an advisory of OSV, with its source and the licence of its text."""

    __tablename__ = "sillage_advisory"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    aliases: Mapped[list[str]] = mapped_column(ARRAY(String(100)))
    source: Mapped[str] = mapped_column(String(80))
    licence: Mapped[str] = mapped_column(String(40))
    summary: Mapped[str] = mapped_column(String(300))
    severity: Mapped[str] = mapped_column(String(10))
    severity_origin: Mapped[str] = mapped_column(String(10))
    score: Mapped[float | None]
    vector: Mapped[str] = mapped_column(String(200))
    published: Mapped[datetime | None] = mapped_column(Moment)
    # As OSV writes it: another value means that the advisory must be read again.
    modified: Mapped[str] = mapped_column(String(40))
    fixed: Mapped[dict[str, Any]] = mapped_column(JSONB)
    previous_severity: Mapped[str | None] = mapped_column(String(10))
    severity_changed_at: Mapped[datetime | None] = mapped_column(Moment)


class Match(Base):
    """An advisory about a component. It stays, with a date, when OSV withdraws it."""

    __tablename__ = "sillage_match"

    component_id: Mapped[int] = mapped_column(
        ForeignKey(Component.id, ondelete="CASCADE"), primary_key=True
    )
    advisory_id: Mapped[str] = mapped_column(
        ForeignKey(Advisory.id), primary_key=True, index=True
    )
    found_at: Mapped[datetime] = mapped_column(Moment)
    gone_at: Mapped[datetime | None] = mapped_column(Moment)


class Decision(Base):
    """What the vendor says of a vulnerability in a version. Only added, never changed."""

    __tablename__ = "sillage_decision"
    __table_args__ = (
        CheckConstraint(
            "status IN ('investigating', 'affected', 'not_affected', 'fixed')",
            name="status",
        ),
        CheckConstraint(
            "(status = 'not_affected') = (justification <> '')", name="justification"
        ),
        CheckConstraint("(status = 'fixed') = (fixed_in <> '')", name="fixed_in"),
    )

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    version_id: Mapped[UUID] = mapped_column(
        ForeignKey(Version.id, ondelete="CASCADE"), index=True
    )
    # One of the identifiers of the vulnerability: it may get others later.
    vulnerability: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20))
    justification: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str] = mapped_column(String(1000))
    fixed_in: Mapped[str] = mapped_column(String(64))
    author: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(Moment, server_default=func.now())


class Run(Base):
    """A time when OSV was asked, to say how fresh the answers are."""

    __tablename__ = "sillage_run"

    id: Mapped[int] = mapped_column(Identity(always=True), primary_key=True)
    finished_at: Mapped[datetime] = mapped_column(Moment, index=True)
    components: Mapped[int]
    requests: Mapped[int]
    # Why it stopped, empty when it did not.
    error: Mapped[str] = mapped_column(String(200))
