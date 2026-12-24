# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of the account: what the customer sees, takes away, and deletes."""

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from vps_api.chevetre import accounts, billing, ledger
from vps_api.chevetre.access import RUNNING
from vps_api.chevetre.accounts import FromThePage, Someone
from vps_api.chevetre.context import Shared
from vps_api.chevetre.limits import problem
from vps_api.database import DatabaseSession
from vps_bdd.models.chevetre import (
    Account,
    Download,
    Order,
    SignedIn,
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


@router.get("/account/export")
def export(
    shared: Shared, session: DatabaseSession, account: Someone, response: Response
) -> dict[str, Any]:
    """All that is kept about a person, but the secrets, whose hashes say nothing."""
    response.headers["Content-Disposition"] = 'attachment; filename="chevetre.json"'
    orders = select(Order).where(Order.account_id == account.id)
    sessions = select(SignedIn).where(SignedIn.account_id == account.id)
    return {
        "email": account.email,
        "created_at": iso(account.created_at),
        "seen_at": iso(account.seen_at),
        "stripe_customer": account.stripe_customer_id,
        "sessions": [
            {"created_at": iso(one.created_at), "expires_at": iso(one.expires_at)}
            for one in session.scalars(sessions)
        ],
        "orders": [
            {
                "id": str(order.id),
                "created_at": iso(order.created_at),
                "period": order.period,
                "amount": order.amount,
                "currency": order.currency,
                "terms_version": order.terms_version,
                "as_business": order.as_business,
                "delivery_asked_at": iso(order.delivery_asked_at),
                "withdrawn_at": iso(order.withdrawn_at),
            }
            for order in session.scalars(orders.order_by(Order.created_at))
        ],
        "subscriptions": [
            {
                "id": one.id,
                "status": one.status,
                "period": one.period,
                "started_at": iso(one.started_at),
                "period_start": iso(one.period_start),
                "period_end": iso(one.period_end),
                "ends_at": iso(one.ends_at),
                "unpaid_since": iso(one.unpaid_since),
                "blocked": one.blocked,
            }
            for one in billing.subscriptions_of(session, account)
        ],
        "downloads": downloads_of(session, account.id),
        "tokens": tokens_of(session, account.id),
    }


class Farewell(BaseModel):
    # The person writes it again: this cannot be undone.
    email: str = Field(max_length=300)


@router.delete("/account", dependencies=[FromThePage])
def forget(
    farewell: Farewell,
    request: Request,
    response: Response,
    shared: Shared,
    session: DatabaseSession,
    account: Someone,
) -> dict[str, Any]:
    """Deletes the account and all that is kept with it.

    A running subscription is cancelled first: when Stripe does not do it, nothing is deleted,
    for the customer would keep paying for nothing. The invoices stay at Stripe: the law asks
    the seller to keep them.
    """
    if farewell.email.strip().lower() != account.email:
        raise problem(409, "email", "this is not the address of the account")
    session.get(Account, account.id, with_for_update=True)
    if account.stripe_customer_id:
        gateway = billing.gateway_of(shared)
        billing.close_former_pages(session, gateway, account)
        ledger.sync(session, gateway, account.id)
        for subscription in billing.subscriptions_of(session, account):
            if subscription.status in RUNNING:
                gateway.cancel_now(subscription.id)
    session.execute(delete(Account).where(Account.id == account.id))
    session.commit()
    accounts.clear_cookie(response)
    return {}
