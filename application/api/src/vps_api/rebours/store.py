# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The plans in the database, and the secrets of their links. There are no accounts.

A secret holds 256 random bits: its hash needs no salt, and nobody can guess it. It is shown
once, travels in the Authorization header, and is never written anywhere.
"""

import hashlib
import secrets
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from vps_api.rebours.plan import Plan
from vps_bdd.models.rebours import CropPlan

# So that the tools that look for leaked secrets, and people, know what they see.
PREFIX = "rebours_key_"
# More than a year: a plan is opened again for the next season.
KEPT = timedelta(days=400)


def _hash(secret: str) -> bytes:
    return hashlib.sha256(secret.encode()).digest()


def hash_in(header: str | None) -> bytes | None:
    """The hash of the secret of an Authorization header, when it can be one of ours."""
    scheme, _, secret = (header or "").partition(" ")
    secret = secret.strip()
    if scheme.lower() != "bearer" or len(secret) > 100:
        return None
    return _hash(secret) if secret.startswith(PREFIX) else None


def _today() -> datetime:
    """Without the hour: when somebody works on a plan is nobody's business."""
    return datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def create(session: Session, plan: Plan) -> tuple[str, CropPlan]:
    """A new plan and its secret. The ones that nobody opens any more leave at that time."""
    session.execute(delete(CropPlan).where(CropPlan.used_at < _today() - KEPT))
    secret = PREFIX + secrets.token_urlsafe(32)
    kept = CropPlan(
        secret_hash=_hash(secret),
        content=plan.model_dump(mode="json"),
        used_at=_today(),
    )
    session.add(kept)
    session.commit()
    return secret, kept


def find(session: Session, secret_hash: bytes) -> CropPlan | None:
    kept = session.scalar(
        select(CropPlan).where(
            CropPlan.secret_hash == secret_hash, CropPlan.used_at >= _today() - KEPT
        )
    )
    if kept and kept.used_at < _today():
        kept.used_at = _today()
        session.commit()
    return kept


def replace(session: Session, kept: CropPlan, plan: Plan, revision: int) -> bool:
    """Writes the plan, unless another page wrote it since that revision."""
    changed = session.execute(
        update(CropPlan)
        .where(CropPlan.id == kept.id, CropPlan.revision == revision)
        .values(content=plan.model_dump(mode="json"), revision=revision + 1)
        .returning(CropPlan.id)
    ).first()
    session.commit()
    session.expire_all()
    return changed is not None


def expiry(kept: CropPlan) -> date:
    return (kept.used_at.astimezone(UTC) + KEPT).date()
