# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The logbook of an invoicing tool: which faults come back, version after version.

There are no accounts. The secret of the link holds 256 random bits, so its hash needs no
salt. It is shown once, travels in the Authorization header, and is never written.
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from vps_api.recto.rules import title_of
from vps_bdd.models.recto import Check, Log

# So that the tools that look for leaked secrets, and people, know what they see.
PREFIX = "recto_key_"
UNUSED = timedelta(days=365)
MAX_LOGS = 5_000
MAX_CHECKS = 500


def hash_of(secret: str) -> bytes:
    return hashlib.sha256(secret.encode()).digest()


def bearer(header: str | None) -> bytes | None:
    """The hash of the secret of an Authorization header, when it can be one of ours."""
    scheme, _, secret = (header or "").partition(" ")
    secret = secret.strip()
    if scheme.lower() != "bearer" or len(secret) > 100:
        return None
    return hash_of(secret) if secret.startswith(PREFIX) else None


def create(session: Session, name: str) -> str | None:
    """The secret of a new logbook. Nothing when there are too many of them."""
    session.execute(delete(Log).where(Log.used_at < datetime.now(UTC) - UNUSED))
    count = session.scalar(select(func.count(Log.id))) or 0
    if count >= MAX_LOGS:
        session.commit()
        return None
    secret = PREFIX + secrets.token_urlsafe(32)
    session.add(Log(name=name, secret_hash=hash_of(secret)))
    session.commit()
    return secret


def open_log(session: Session, secret: bytes) -> Log | None:
    log = session.scalar(select(Log).where(Log.secret_hash == secret))
    now = datetime.now(UTC)
    if log is None or log.used_at < now - UNUSED:
        return None
    if log.used_at < now - timedelta(days=1):
        log.used_at = now
        session.commit()
    return log


def record(
    session: Session, log_id: UUID, version: str, report: dict[str, Any]
) -> None:
    """Keeps the codes of the faults. The oldest checks leave when there are too many."""

    def codes(level: str) -> list[str]:
        return sorted(
            {fault["code"] for fault in report["faults"] if fault["level"] == level}
        )

    session.add(
        Check(
            log_id=log_id,
            version=version,
            kind=report["kind"],
            errors=codes("error"),
            warnings=codes("warning"),
        )
    )
    session.flush()
    kept = (
        select(Check.id)
        .where(Check.log_id == log_id)
        .order_by(Check.checked_at.desc(), Check.id)
        .limit(MAX_CHECKS)
    )
    session.execute(delete(Check).where(Check.log_id == log_id, Check.id.not_in(kept)))
    session.commit()


def read(session: Session, log: Log) -> dict[str, Any]:
    checks = session.scalars(
        select(Check)
        .where(Check.log_id == log.id)
        .order_by(Check.checked_at.desc(), Check.id)
    ).all()
    codes = {code for one in checks for code in (*one.errors, *one.warnings)}
    return {
        "name": log.name,
        "deleted_on": (log.used_at + UNUSED).date().isoformat(),
        "titles": {code: title_of(code) for code in sorted(codes)},
        "checks": [
            {
                "id": str(one.id),
                "at": one.checked_at.isoformat(timespec="seconds"),
                "version": one.version,
                "kind": one.kind,
                "errors": one.errors,
                "warnings": one.warnings,
            }
            for one in checks
        ],
    }
