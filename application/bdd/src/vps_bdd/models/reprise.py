# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The tables of reprise: the sites, their reports, and the faults that go through them."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    LargeBinary,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vps_bdd.base import Base


class Site(Base):
    """A web site that is followed. Nobody has an account: a link opens it."""

    __tablename__ = "reprise_site"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    # An invented site, made by a visitor who looks around.
    example: Mapped[bool]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Pushed back each time that the site is used.
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Key(Base):
    """What a secret opens. The secret itself is never written, only its SHA-256."""

    __tablename__ = "reprise_key"
    __table_args__ = (
        UniqueConstraint("site_id", "role"),
        CheckConstraint("role IN ('owner', 'reader', 'sender')", name="role"),
    )

    hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    site_id: Mapped[int] = mapped_column(
        ForeignKey("reprise_site.id", ondelete="CASCADE")
    )
    role: Mapped[str] = mapped_column(Text)


class Report(Base):
    """What the tools said of some pages, one day. The files themselves are not kept."""

    __tablename__ = "reprise_report"
    __table_args__ = (UniqueConstraint("site_id", "number"),)

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    site_id: Mapped[int] = mapped_column(
        ForeignKey("reprise_site.id", ondelete="CASCADE")
    )
    number: Mapped[int]
    # SHA-256 of what was sent: the same file twice is a mistake.
    digest: Mapped[bytes] = mapped_column(LargeBinary)
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    tools: Mapped[list[str]] = mapped_column(JSONB)
    pages: Mapped[list[str]] = mapped_column(JSONB)
    # The rules that ran on one page at least.
    rules: Mapped[list[str]] = mapped_column(JSONB)
    # The criteria of the RGAA that these rules are about, for the tools that say it.
    criteria: Mapped[list[str]] = mapped_column(JSONB)
    occurrences: Mapped[int]


class Fault(Base):
    """A rule that a component does not respect, or what a person found."""

    __tablename__ = "reprise_fault"
    __table_args__ = (
        UniqueConstraint("site_id", "number"),
        CheckConstraint(
            "impact IN ('minor', 'moderate', 'serious', 'critical')", name="impact"
        ),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    site_id: Mapped[int] = mapped_column(
        ForeignKey("reprise_site.id", ondelete="CASCADE")
    )
    # How people name it.
    number: Mapped[int]
    # "axe:image-alt"; none when a person found it.
    rule: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    impact: Mapped[str | None] = mapped_column(Text)
    wcag: Mapped[list[str]] = mapped_column(JSONB)
    rgaa: Mapped[list[str]] = mapped_column(JSONB)
    # What a person found: where, in which component, and who it stops.
    pages: Mapped[list[str]] = mapped_column(JSONB)
    component: Mapped[str] = mapped_column(Text)
    who: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Mark(Base):
    """How a fault looks. It gets one more each time that it is recognised with another look."""

    __tablename__ = "reprise_mark"
    __table_args__ = (UniqueConstraint("site_id", "key"),)

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    site_id: Mapped[int] = mapped_column(
        ForeignKey("reprise_site.id", ondelete="CASCADE")
    )
    fault_id: Mapped[int] = mapped_column(
        ForeignKey("reprise_fault.id", ondelete="CASCADE"), index=True
    )
    # The report that showed this look first.
    report_id: Mapped[int] = mapped_column(
        ForeignKey("reprise_report.id", ondelete="CASCADE"), index=True
    )
    key: Mapped[bytes] = mapped_column(LargeBinary)
    traits: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Why this look was given to the fault: "new", "alike" or "person".
    how: Mapped[str] = mapped_column(Text)
    score: Mapped[int] = mapped_column(SmallInteger)
    reasons: Mapped[list[str]] = mapped_column(JSONB)
    # The fault that it may be, until a person says it.
    maybe_id: Mapped[int | None] = mapped_column(
        ForeignKey("reprise_fault.id", ondelete="SET NULL"), index=True
    )


class Sighting(Base):
    """What a report says of a fault on a page. No line: the report did not look."""

    __tablename__ = "reprise_sighting"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('seen', 'doubt', 'passed', 'absent', 'gone')", name="outcome"
        ),
        Index(None, "report_id"),
    )

    mark_id: Mapped[int] = mapped_column(
        ForeignKey("reprise_mark.id", ondelete="CASCADE"), primary_key=True
    )
    report_id: Mapped[int] = mapped_column(
        ForeignKey("reprise_report.id", ondelete="CASCADE"), primary_key=True
    )
    page: Mapped[str] = mapped_column(Text, primary_key=True)
    outcome: Mapped[str] = mapped_column(Text)
    count: Mapped[int]
    # One of the occurrences, to find it.
    selector: Mapped[str] = mapped_column(Text)
    snippet: Mapped[str] = mapped_column(Text)


class Note(Base):
    """What a person says of a fault, with its date. Never changed, only followed by another."""

    __tablename__ = "reprise_note"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('comment', 'claimed', 'verified', 'still', 'confirmed',"
            " 'dismissed', 'reopened')",
            name="kind",
        ),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    fault_id: Mapped[int] = mapped_column(
        ForeignKey("reprise_fault.id", ondelete="CASCADE"), index=True
    )
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    kind: Mapped[str] = mapped_column(Text)
    author: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
