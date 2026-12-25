# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The inference: the keys, what was consumed, and the Spaces of Hugging Face that compute.

No prompt nor answer is ever written here. The pictures of a job are, for a short time: the
ones that were sent until they are retouched, the ones that are given back until they expire.
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    LargeBinary,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vps_bdd.base import Base
from vps_bdd.models.chevetre import Account, Digest, Moment, now


class Key(Base):
    """What a program calls the api with. It is shown once: only its SHA-256 is kept."""

    __tablename__ = "inference_key"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey(Account.id, ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(60))
    key_hash: Mapped[str] = mapped_column(Digest, unique=True)
    # Its last letters, to tell it from another one.
    hint: Mapped[str] = mapped_column(String(4))
    # What it may use in a month, in thousandths of a credit. None: all that the plan holds.
    monthly_limit: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(Moment, default=now)
    revoked_at: Mapped[datetime | None] = mapped_column(Moment)
    used_on: Mapped[date | None]


class Allowance(Base):
    """What was used of a month, by an account or by one of its keys.

    One row that is locked by each change: two requests at the same time cannot both take the
    last credit.
    """

    __tablename__ = "inference_allowance"
    __table_args__ = (CheckConstraint("used >= 0", name="used"),)

    # The account, or the key.
    owner_id: Mapped[UUID] = mapped_column(primary_key=True)
    starts_at: Mapped[datetime] = mapped_column(Moment, primary_key=True)
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey(Account.id, ondelete="CASCADE"), index=True
    )
    used: Mapped[int] = mapped_column(BigInteger, default=0)


class Usage(Base):
    """A request: what was set aside for it, then what it really cost. Never what it said."""

    __tablename__ = "inference_usage"
    __table_args__ = (
        Index(None, "account_id", "created_at"),
        CheckConstraint("state IN ('reserved', 'done', 'failed', 'cut')", name="state"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(ForeignKey(Account.id, ondelete="CASCADE"))
    # None from the page.
    key_id: Mapped[UUID | None] = mapped_column(ForeignKey(Key.id, ondelete="SET NULL"))
    # The month that it was taken from.
    starts_at: Mapped[datetime] = mapped_column(Moment)
    created_at: Mapped[datetime] = mapped_column(Moment, default=now)
    ended_at: Mapped[datetime | None] = mapped_column(Moment)
    model: Mapped[str] = mapped_column(String(60))
    state: Mapped[str] = mapped_column(String(10), default="reserved")
    # In thousandths of a credit: what was set aside, then what is charged.
    amount: Mapped[int] = mapped_column(BigInteger)
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    # What the customer waited for before the model began, and what the model took.
    waited_ms: Mapped[int] = mapped_column(default=0)
    took_ms: Mapped[int] = mapped_column(default=0)
    # The code of the error, none when all went well.
    error: Mapped[str] = mapped_column(String(40), default="")


class Calls(Base):
    """How many requests an account sent in a minute, whichever replica received them."""

    __tablename__ = "inference_calls"

    account_id: Mapped[UUID] = mapped_column(
        ForeignKey(Account.id, ondelete="CASCADE"), primary_key=True
    )
    minute: Mapped[datetime] = mapped_column(Moment, primary_key=True)
    count: Mapped[int] = mapped_column(default=0)


class Space(Base):
    """A machine that computes. Its row is locked by each decision about it.

    - stopped: nothing runs, nothing is billed;
    - starting: it was asked to start, and does not answer yet;
    - ready: it takes requests;
    - draining: it ends the ones that it has, and takes no other;
    - stopping: it was asked to pause, which is not confirmed yet.
    """

    __tablename__ = "inference_space"
    __table_args__ = (
        CheckConstraint(
            "state IN ('stopped', 'starting', 'ready', 'draining', 'stopping')",
            name="state",
        ),
    )

    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    state: Mapped[str] = mapped_column(String(10), default="stopped")
    state_since: Mapped[datetime] = mapped_column(Moment, default=now)
    # The start that is billed: its spending is counted together.
    run_id: Mapped[UUID | None]
    started_at: Mapped[datetime | None] = mapped_column(Moment)
    # Until when its cost is already counted in the budget. Nothing is served beyond.
    paid_until: Mapped[datetime | None] = mapped_column(Moment)
    # The end of the last request, and whose it was.
    used_at: Mapped[datetime | None] = mapped_column(Moment)
    used_by: Mapped[UUID | None]
    # Who made it start: this is charged with their first request that it serves.
    woken_by: Mapped[UUID | None]
    # After a failure, it is not started again before.
    retry_at: Mapped[datetime | None] = mapped_column(Moment)
    failures: Mapped[int] = mapped_column(default=0)
    detail: Mapped[str] = mapped_column(String(200), default="")
    # When Hugging Face was last asked about it.
    checked_at: Mapped[datetime | None] = mapped_column(Moment)
    # How long the last start took: what the page announces.
    start_seconds: Mapped[int | None]
    # The process that decides, and until when it is believed to be alive.
    keeper: Mapped[str] = mapped_column(String(40), default="")
    keeper_until: Mapped[datetime | None] = mapped_column(Moment)


class Ticket(Base):
    """A request that waits for a Space, or that runs on it until a given time."""

    __tablename__ = "inference_ticket"
    __table_args__ = (Index(None, "space_name", "created_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    space_name: Mapped[str] = mapped_column(ForeignKey(Space.name, ondelete="CASCADE"))
    # Not a foreign key: an account that is deleted does not cut its last request.
    account_id: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(Moment, default=now)
    # The last sign of the request that waits: it may have been given up.
    beat_at: Mapped[datetime] = mapped_column(Moment, default=now)
    # Once it runs. The request is stopped before this time, whatever happens to its process.
    lease_until: Mapped[datetime | None] = mapped_column(Moment)


class Spending(Base):
    """A few minutes of a machine that is billed, counted before they are used."""

    __tablename__ = "inference_spending"
    __table_args__ = (CheckConstraint("micros >= 0", name="micros"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    space_name: Mapped[str] = mapped_column(String(40))
    run_id: Mapped[UUID] = mapped_column(index=True)
    # Whose request it was for. Kept without the account, once it is deleted.
    account_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(Account.id, ondelete="SET NULL"), index=True
    )
    starts_at: Mapped[datetime] = mapped_column(Moment, index=True)
    ends_at: Mapped[datetime] = mapped_column(Moment)
    # Millionths of a dollar.
    micros: Mapped[int] = mapped_column(BigInteger)


class Strike(Base):
    """A request that the rules of use refused. Only its reason is kept, never what it said."""

    __tablename__ = "inference_strike"
    __table_args__ = (Index(None, "account_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(ForeignKey(Account.id, ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(Moment, default=now)
    reason: Mapped[str] = mapped_column(String(40))


class Suspension(Base):
    """An account whose keys are refused, until the owner lifts it."""

    __tablename__ = "inference_suspension"

    account_id: Mapped[UUID] = mapped_column(
        ForeignKey(Account.id, ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(Moment, default=now)
    reason: Mapped[str] = mapped_column(String(40))


class Note(Base):
    """What somebody tells the owner: an abuse, or a model that is missing."""

    __tablename__ = "inference_note"
    __table_args__ = (CheckConstraint("kind IN ('report', 'wish')", name="kind"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[str] = mapped_column(String(10))
    # None for a report: anybody may send one.
    account_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(Account.id, ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(Moment, default=now, index=True)
    text: Mapped[str] = mapped_column(String(1000))
    # Where to answer, when the person gave it.
    contact: Mapped[str] = mapped_column(String(254), default="")


class Job(Base):
    """Several pictures for one operation."""

    __tablename__ = "inference_job"
    __table_args__ = (
        CheckConstraint(
            "state IN ('open', 'queued', 'done', 'cancelled')", name="state"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey(Account.id, ondelete="CASCADE"), index=True
    )
    key_id: Mapped[UUID | None] = mapped_column(ForeignKey(Key.id, ondelete="SET NULL"))
    operation: Mapped[str] = mapped_column(String(20))
    options: Mapped[dict[str, Any]] = mapped_column(JSONB)
    state: Mapped[str] = mapped_column(String(10), default="open")
    created_at: Mapped[datetime] = mapped_column(Moment, default=now)
    # The job and its pictures are deleted then.
    expires_at: Mapped[datetime] = mapped_column(Moment, index=True)
    # The process that works on it, and until when it is believed to be alive.
    runner: Mapped[str] = mapped_column(String(40), default="")
    runner_until: Mapped[datetime | None] = mapped_column(Moment)


class JobPicture(Base):
    __tablename__ = "inference_job_picture"
    __table_args__ = (
        CheckConstraint("state IN ('waiting', 'done', 'failed')", name="state"),
    )

    job_id: Mapped[UUID] = mapped_column(
        ForeignKey(Job.id, ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(primary_key=True)
    state: Mapped[str] = mapped_column(String(10), default="waiting")
    # The picture that was sent, then the one that is given back.
    content: Mapped[bytes | None] = mapped_column(LargeBinary)
    size: Mapped[int]
    media_type: Mapped[str] = mapped_column(String(20))
    # The light that was measured, for a series.
    light: Mapped[dict[str, float] | None] = mapped_column(JSONB)
    report: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str] = mapped_column(String(40), default="")
