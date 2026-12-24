# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of the account: what the customer sees."""

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from vps_api.chevetre import billing, ledger
from vps_api.chevetre.accounts import Someone
from vps_api.chevetre.context import Shared
from vps_api.database import DatabaseSession
from vps_bdd.models.chevetre import (
    Download,
    Token,
    Version,
)

router = APIRouter()


def iso(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment else None


def downloads_of(session: Session, account: UUID) -> list[dict[str, Any]]:
    """What was delivered, from the last one to the first one."""
    query = (
        select(Download.delivered_at, Download.via, Version)
        .join(Version, Version.id == Download.version_id)
        .where(Download.account_id == account, Download.delivered_at.is_not(None))
        .order_by(Download.delivered_at.desc())
    )
    return [
        {
            "slug": version.solution_slug,
            "number": version.number,
            "at": iso(at),
            "via": via,
        }
        for at, via, version in session.execute(query)
    ]


def tokens_of(session: Session, account: UUID) -> list[dict[str, Any]]:
    query = select(Token).where(Token.account_id == account).order_by(Token.created_at)
    return [
        {
            "id": str(token.id),
            "name": token.name,
            "created_at": iso(token.created_at),
            "expires_at": iso(token.expires_at),
            "used_on": token.used_on.isoformat() if token.used_on else None,
        }
        for token in session.scalars(query)
    ]


@router.get("/account")
def show(shared: Shared, session: DatabaseSession, account: Someone) -> dict[str, Any]:
    """The account, its subscription, its downloads and its tokens."""
    access = ledger.checked(session, shared, account.id)
    return {
        "email": account.email,
        "subscription": billing.summary(shared, access),
        "downloads": downloads_of(session, account.id),
        "tokens": tokens_of(session, account.id),
    }
