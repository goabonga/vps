# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of the page: the offer, the keys, the consumption, the wishes and the reports.

They are for the browser that is signed in, not for the programs: see v1.py.
"""

from datetime import timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Query, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import func, select

from vps_api.chevetre.accounts import FromThePage, now
from vps_api.chevetre.accounts import Someone as SignedIn
from vps_api.chevetre.context import Shared
from vps_api.chevetre.limits import Rate
from vps_api.database import DatabaseSession
from vps_api.inference import meter, status, texts
from vps_api.inference.catalogue import CREDIT
from vps_api.inference.errors import ApiError
from vps_api.inference.settings import WORDING
from vps_api.inference.v1 import Shares
from vps_bdd.models.inference import Key, Note, Usage

router = APIRouter()

CHANGES = Rate(60, 3600)
WISHES = Rate(20, 3600)
REPORTS = Rate(5, 3600)
# The notes of a day, from everybody: the database is not theirs.
NOTES = 500
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)
]


@router.get("/offer")
def offer(shared: Shared, engine: Shares, session: DatabaseSession) -> dict[str, Any]:
    """The plans, what is open, and the models."""
    settings = shared.settings
    return {
        "name": WORDING.brand,
        "plans": [
            {
                "name": plan.name,
                "title": plan.title,
                "month": plan.price_month,
                "year": plan.price_year,
                "credits": plan.credits,
                "per_minute": plan.per_minute,
            }
            for plan in settings.plans
        ],
        "currency": settings.currency,
        "note": settings.price_note,
        "terms_version": settings.terms_version,
        "grace_days": settings.grace_days,
        # What is open: the page does not show a button that cannot work.
        "open": {
            "accounts": settings.sends_mail,
            "payment": settings.sells and bool(settings.plans),
        },
        "keep_minutes": engine.settings.keep,
        "wait_seconds": engine.settings.wait,
        "models": status.everything(session, engine.settings),
    }


def described(key: Key, used: int) -> dict[str, Any]:
    limit = key.monthly_limit
    return {
        "id": str(key.id),
        "name": key.name,
        "hint": key.hint,
        "monthly_limit": None if limit is None else limit // CREDIT,
        "used": used / CREDIT,
        "created_at": key.created_at.isoformat(),
        "revoked": bool(key.revoked_at),
        "used_on": key.used_on.isoformat() if key.used_on else None,
    }


@router.get("/consumption")
def consumption(
    shared: Shared, engine: Shares, session: DatabaseSession, account: SignedIn
) -> dict[str, Any]:
    """What the plan holds, what was used of it, the keys, and the days before."""
    try:
        caller = meter.caller_of(session, shared, engine.settings, account)
        month: dict[str, Any] | None = {
            "plan": caller.plan,
            "limit": caller.limit / CREDIT,
            "used": meter.used(session, account.id, caller.starts_at) / CREDIT,
            "ends_at": caller.ends_at.isoformat(),
            "per_minute": caller.per_minute,
        }
        closed = None
    except ApiError as error:
        month, closed = None, {"code": error.code, "message": str(error)}
    keys = session.scalars(
        select(Key)
        .where(Key.account_id == account.id)
        .order_by(Key.revoked_at.is_not(None), Key.created_at.desc())
        .limit(50)
    ).all()
    since = select(
        Usage.key_id, func.coalesce(func.sum(Usage.amount), 0).label("used")
    ).where(
        Usage.account_id == account.id,
        Usage.starts_at == caller.starts_at if month else Usage.id.is_(None),
    )
    of_key = {
        key: int(used) for key, used in session.execute(since.group_by(Usage.key_id))
    }
    day = func.date(func.timezone("UTC", Usage.created_at))
    days = session.execute(
        select(
            day,
            Usage.model,
            func.count(),
            func.count().filter(Usage.state == "failed"),
            func.sum(Usage.amount),
        )
        .where(
            Usage.account_id == account.id,
            Usage.created_at > now() - timedelta(days=31),
        )
        .group_by(day, Usage.model)
        .order_by(day.desc(), Usage.model)
    )
    return {
        "month": month,
        "closed": closed,
        "keys": [described(key, of_key.get(key.id, 0)) for key in keys],
        "days": [
            {
                "day": str(when),
                "model": model,
                "requests": count,
                "failed": failed,
                "credits": int(amount) / CREDIT,
            }
            for when, model, count, failed, amount in days
        ],
    }


@router.get("/history")
def history(
    session: DatabaseSession,
    account: SignedIn,
    page: Annotated[int, Query(ge=0, le=1000)] = 0,
) -> dict[str, Any]:
    """The requests one by one. What they said was not kept."""
    rows = session.execute(
        select(Usage, Key.name)
        .outerjoin(Key, Key.id == Usage.key_id)
        .where(Usage.account_id == account.id)
        .order_by(Usage.created_at.desc(), Usage.id)
        .offset(page * 50)
        .limit(51)
    ).all()
    return {
        "requests": [
            {
                "at": usage.created_at.isoformat(),
                "key": name,
                "model": usage.model,
                "state": usage.state,
                "error": usage.error or None,
                "credits": usage.amount / CREDIT,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "waited_ms": usage.waited_ms,
                "took_ms": usage.took_ms,
            }
            for usage, name in rows[:50]
        ],
        "more": len(rows) > 50,
    }


class NewKey(BaseModel):
    name: Name
    # In credits. None: all that the plan holds.
    monthly_limit: int | None = Field(default=None, ge=1, le=10_000_000)


@router.post("/keys", status_code=201, dependencies=[FromThePage])
def create_key(
    wanted: NewKey,
    request: Request,
    shared: Shared,
    session: DatabaseSession,
    account: SignedIn,
) -> dict[str, Any]:
    """A key. Its secret is in this answer, and never again."""
    shared.limiter.hit("keys", request, CHANGES)
    limit = wanted.monthly_limit
    key, secret = meter.new_key(
        session, account.id, wanted.name, None if limit is None else limit * CREDIT
    )
    answer = {**described(key, 0), "secret": secret}
    session.commit()
    return answer


@router.delete("/keys/{key_id}", dependencies=[FromThePage])
def revoke_key(
    key_id: UUID, session: DatabaseSession, account: SignedIn
) -> dict[str, Any]:
    """Revokes a key, at once and for good."""
    key = session.get(Key, key_id)
    if not key or key.account_id != account.id:
        raise ApiError(404, "key_not_found", "there is no such key")
    key.revoked_at = key.revoked_at or now()
    session.commit()
    return {"id": str(key_id), "revoked": True}


class Wish(BaseModel):
    """The model that is missing: its id on Hugging Face."""

    model: str = Field(pattern=r"^[a-zA-Z0-9][\w.-]{0,95}/[\w.-]{1,96}$")


class Report(BaseModel):
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=10, max_length=1000)
    ]
    # Where to answer, for whoever wants an answer.
    contact: str = Field(default="", max_length=254)


@router.post("/wishes", status_code=201, dependencies=[FromThePage])
def wish(
    wanted: Wish,
    request: Request,
    shared: Shared,
    session: DatabaseSession,
    account: SignedIn,
) -> dict[str, bool]:
    """Asks the owner for a model."""
    shared.limiter.hit("wishes", request, WISHES)
    session.add(Note(kind="wish", account_id=account.id, text=wanted.model))
    session.commit()
    return {"sent": True}


@router.post("/reports", status_code=201, dependencies=[FromThePage])
def report(
    told: Report,
    request: Request,
    shared: Shared,
    session: DatabaseSession,
    after: BackgroundTasks,
) -> dict[str, bool]:
    """Tells the owner of an abuse. Anybody may."""
    shared.limiter.hit("reports", request, REPORTS)
    today = select(func.count()).select_from(Note)
    today = today.where(Note.created_at > now() - timedelta(days=1))
    if (session.scalar(today) or 0) >= NOTES:
        raise ApiError(503, "busy", "too many reports today: write to the owner")
    last = select(func.max(Note.created_at)).where(Note.kind == "report")
    before = session.scalar(last)
    session.add(Note(kind="report", text=told.text, contact=told.contact))
    session.commit()
    owner = shared.settings.mail_owner
    if owner and (not before or before < now() - timedelta(hours=1)):
        after.add_task(
            shared.mailer.send, owner, *texts.report_to_review(shared.settings)
        )
    return {"sent": True}
