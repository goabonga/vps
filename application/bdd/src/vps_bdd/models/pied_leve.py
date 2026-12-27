# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Pied leve: the events, their posts and shifts, the volunteers and who works when.

Everything belongs to an event, and goes away with it some days after its end. The hours are
the ones of the clock where the event is, without a time zone.
"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    LargeBinary,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from vps_bdd.base import Base

Moment = DateTime(timezone=True)
OnSite = DateTime(timezone=False)


class Event(Base):
    """What the link of the coordinator opens. Only the hash of its secret is kept."""

    __tablename__ = "pied_leve_event"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    secret_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    name: Mapped[str] = mapped_column(String(80))
    # Whom the volunteers call.
    contact: Mapped[str] = mapped_column(String(100))
    # The rules, in minutes.
    pause: Mapped[int]
    rest: Mapped[int]
    day_limit: Mapped[int]
    # One more at each change of the plan: a proposal is made for one of them.
    revision: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(Moment, server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(Moment, index=True)


class Post(Base):
    __tablename__ = "pied_leve_post"
    __table_args__ = (UniqueConstraint("event_id", "name"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(ForeignKey(Event.id, ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(60))
    place: Mapped[str] = mapped_column(String(60))
    skill: Mapped[str] = mapped_column(String(40))


class Shift(Base):
    __tablename__ = "pied_leve_shift"
    __table_args__ = (
        CheckConstraint("starts_at < ends_at", name="order"),
        CheckConstraint("0 <= minimum AND minimum <= needed", name="need"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    post_id: Mapped[UUID] = mapped_column(
        ForeignKey(Post.id, ondelete="CASCADE"), index=True
    )
    starts_at: Mapped[datetime] = mapped_column(OnSite)
    ends_at: Mapped[datetime] = mapped_column(OnSite)
    needed: Mapped[int]
    minimum: Mapped[int]


class Volunteer(Base):
    """The least that a plan needs: neither a birth date, nor an address, nor a reason."""

    __tablename__ = "pied_leve_volunteer"
    __table_args__ = (UniqueConstraint("event_id", "name"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    event_id: Mapped[UUID] = mapped_column(ForeignKey(Event.id, ondelete="CASCADE"))
    # Of the secret of the personal link, which is made from the one of the coordinator.
    secret_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    name: Mapped[str] = mapped_column(String(60))
    contact: Mapped[str] = mapped_column(String(100))
    skills: Mapped[list[str]] = mapped_column(ARRAY(String(40)))
    # The friends who asked to work together have the same one.
    circle: Mapped[str] = mapped_column(String(60))
    # Names of posts.
    wishes: Mapped[list[str]] = mapped_column(ARRAY(String(60)))
    refuses: Mapped[list[str]] = mapped_column(ARRAY(String(60)))
    # Offered to help when somebody is missing.
    standby: Mapped[bool]


class Away(Base):
    """When a volunteer is not there."""

    __tablename__ = "pied_leve_away"
    __table_args__ = (CheckConstraint("starts_at < ends_at", name="order"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    volunteer_id: Mapped[UUID] = mapped_column(
        ForeignKey(Volunteer.id, ondelete="CASCADE"), index=True
    )
    starts_at: Mapped[datetime] = mapped_column(OnSite)
    ends_at: Mapped[datetime] = mapped_column(OnSite)
    # Learnt after the plan was made: the shifts are to cover again.
    unexpected: Mapped[bool]


class Assignment(Base):
    """A shift given to a volunteer, who may be absent."""

    __tablename__ = "pied_leve_assignment"

    volunteer_id: Mapped[UUID] = mapped_column(
        ForeignKey(Volunteer.id, ondelete="CASCADE"), primary_key=True
    )
    shift_id: Mapped[UUID] = mapped_column(
        ForeignKey(Shift.id, ondelete="CASCADE"), primary_key=True, index=True
    )


class Notice(Base):
    """What a volunteer must be told: their shifts changed."""

    __tablename__ = "pied_leve_notice"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    volunteer_id: Mapped[UUID] = mapped_column(
        ForeignKey(Volunteer.id, ondelete="CASCADE"), index=True
    )
    added: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid()))
    removed: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid()))
    created_at: Mapped[datetime] = mapped_column(Moment, server_default=func.now())
    # By the coordinator, and by the volunteer in the personal page.
    told_at: Mapped[datetime | None] = mapped_column(Moment)
    seen_at: Mapped[datetime | None] = mapped_column(Moment)
