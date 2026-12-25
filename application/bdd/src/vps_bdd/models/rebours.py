# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Rebours: the crop plans, each one opened by its link."""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import DateTime, LargeBinary, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vps_bdd.base import Base

Moment = DateTime(timezone=True)


class CropPlan(Base):
    """What a secret link opens. Only the hash of the secret is kept.

    A plan is always read, checked and computed whole, so it is one document. What is computed
    from it is not kept.
    """

    __tablename__ = "rebours_plan"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    secret_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Grows at each change: two open pages do not erase the work of each other.
    revision: Mapped[int] = mapped_column(server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(Moment, server_default=func.now())
    # Rounded to the day. A plan that nobody opens is deleted.
    used_at: Mapped[datetime] = mapped_column(
        Moment, server_default=func.now(), index=True
    )
