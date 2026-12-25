# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of the account: what the customer sees, takes away, and deletes."""

from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from vps_api.chevetre import accounts, billing, ledger
from vps_api.chevetre.access import RUNNING
from vps_api.chevetre.accounts import FromThePage, Someone
from vps_api.chevetre.context import Shared
from vps_api.chevetre.limits import problem
from vps_api.database import DatabaseSession
from vps_bdd.models.chevetre import Account, Order, SignedIn, Subscription
from vps_bdd.models.inference import Job, Key, Usage

router = APIRouter()


@router.get("/account")
def show(shared: Shared, session: DatabaseSession, account: Someone) -> dict[str, Any]:
    """The account and its subscription."""
    access = ledger.checked(session, shared, account.id)
    return {
        "email": account.email,
        "subscription": billing.summary(shared, access),
    }


def told(row: object, *names: str) -> dict[str, Any]:
    """Some fields of a row, in JSON."""
    values = {name: getattr(row, name) for name in names}
    return {
        name: value.isoformat() if isinstance(value, date | datetime) else value
        for name, value in values.items()
    }


@router.get("/account/export")
def export(
    session: DatabaseSession, account: Someone, response: Response
) -> dict[str, Any]:
    """All that is kept about a person, but the secrets, whose hashes say nothing."""
    response.headers["Content-Disposition"] = 'attachment; filename="account.json"'
    kept: list[tuple[str, Any, tuple[str, ...]]] = [
        ("sessions", SignedIn, ("created_at", "expires_at")),
        (
            "orders",
            Order,
            (
                *("id", "created_at", "plan", "period", "amount", "currency"),
                *("terms_version", "as_business", "delivery_asked_at", "withdrawn_at"),
            ),
        ),
        (
            "subscriptions",
            Subscription,
            (
                *("id", "status", "price_id", "period", "started_at", "period_start"),
                *("period_end", "ends_at", "unpaid_since", "blocked"),
            ),
        ),
        ("keys", Key, ("name", "hint", "created_at", "used_on", "revoked_at")),
        (
            "requests",
            Usage,
            (
                *("created_at", "model", "state", "error", "amount"),
                *("input_tokens", "output_tokens", "waited_ms", "took_ms"),
            ),
        ),
        ("jobs", Job, ("id", "created_at", "operation", "state", "expires_at")),
    ]
    return {
        **told(account, "email", "created_at", "seen_at"),
        "stripe_customer": account.stripe_customer_id,
        **{
            title: [
                told(row, *names)
                for row in session.scalars(
                    select(table).where(table.account_id == account.id)
                )
            ]
            for title, table, names in kept
        },
    }


class Farewell(BaseModel):
    # The person writes it again: this cannot be undone.
    email: str = Field(max_length=300)


@router.delete("/account", dependencies=[FromThePage])
def forget(
    farewell: Farewell,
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
