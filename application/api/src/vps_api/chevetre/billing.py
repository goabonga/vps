# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of the subscription: the payment, its changes, and the webhook of Stripe."""

from datetime import timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from vps_api.chevetre import ledger, texts
from vps_api.chevetre.access import RUNNING, Access, may_withdraw
from vps_api.chevetre.accounts import FromThePage, Someone, now
from vps_api.chevetre.context import Context, Shared
from vps_api.chevetre.gateway import Gateway
from vps_api.chevetre.limits import Rate, problem
from vps_api.database import DatabaseSession
from vps_bdd.models.chevetre import Account, Order, Subscription

router = APIRouter()

PAYMENTS = Rate(20, 3600)
CHANGES = Rate(30, 3600)


class Wanted(BaseModel):
    """What the page showed, and what the customer ticked."""

    # One of the plans, when there are several.
    plan: str = Field(default="", max_length=40)
    period: Literal["month", "year"]
    amount: int = Field(gt=0, le=10_000_000)
    terms_version: str = Field(min_length=1, max_length=40)
    accepts_terms: Literal[True]
    as_business: bool


def gateway_of(shared: Shared) -> Gateway:
    if not shared.gateway:
        raise problem(409, "closed", "nothing can be bought yet")
    return shared.gateway


Billing = Annotated[Gateway, Depends(gateway_of)]


@router.post("/checkout", dependencies=[FromThePage])
def checkout(
    wanted: Wanted,
    request: Request,
    shared: Shared,
    session: DatabaseSession,
    account: Someone,
) -> dict[str, str]:
    """The address of a page of Stripe where the subscription is paid."""
    settings = shared.settings
    if not settings.sells:
        raise problem(409, "closed", "nothing can be bought yet")
    gateway = gateway_of(shared)
    shared.limiter.hit("checkout", request, PAYMENTS)
    offer = settings.offer(wanted.plan, wanted.period)
    if not offer:
        raise problem(409, "changed", "this plan is not sold, read the prices again")
    amount, name = offer
    if (wanted.amount, wanted.terms_version) != (amount, settings.terms_version):
        # The customer agreed to something else.
        raise problem(409, "changed", "the price or the terms changed, read them again")
    price = gateway.check_price(name, wanted.period, amount, settings.currency)
    # Two requests at the same time wait here: else, there would be two pages to pay on.
    session.get(Account, account.id, with_for_update=True, populate_existing=True)
    if account.stripe_customer_id:
        ledger.sync(session, gateway, account.id)
        if any(one.status in RUNNING for one in subscriptions_of(session, account)):
            session.commit()
            raise problem(409, "subscribed", "there is already a subscription")
    else:
        account.stripe_customer_id = gateway.new_customer(
            str(account.id), account.email
        )
    close_former_pages(session, gateway, account)
    order = Order(
        account_id=account.id,
        plan=wanted.plan,
        period=wanted.period,
        amount=amount,
        currency=settings.currency,
        terms_version=settings.terms_version,
        as_business=wanted.as_business,
    )
    session.add(order)
    session.flush()
    order.stripe_session_id, address = gateway.new_checkout(
        settings,
        account.stripe_customer_id,
        str(order.id),
        price,
        settings.terms_version,
    )
    session.commit()
    return {"url": address}


def subscriptions_of(session: Session, account: Account) -> list[Subscription]:
    query = select(Subscription).where(Subscription.account_id == account.id)
    return list(session.scalars(query))


def close_former_pages(session: Session, gateway: Gateway, account: Account) -> None:
    """The pages of the last day, on which nobody paid."""
    query = select(Order).where(
        Order.account_id == account.id,
        Order.stripe_subscription_id.is_(None),
        Order.stripe_session_id.is_not(None),
        Order.created_at > now() - timedelta(days=1),
    )
    for order in session.scalars(query):
        gateway.close_checkout(order.stripe_session_id or "")


@router.post("/portal", dependencies=[FromThePage])
def portal(
    request: Request, shared: Shared, gateway: Billing, account: Someone
) -> dict[str, str]:
    """The address of the page of Stripe for the card, the invoices and the period."""
    shared.limiter.hit("change", request, CHANGES)
    if not account.stripe_customer_id:
        raise problem(409, "no-subscription", "there is no subscription")
    return {"url": gateway.portal(shared.settings, account.stripe_customer_id)}


@router.post("/cancellation", dependencies=[FromThePage])
def cancel(
    request: Request,
    shared: Shared,
    session: DatabaseSession,
    gateway: Billing,
    account: Someone,
    after: BackgroundTasks,
) -> dict[str, Any]:
    """Stops the renewal. What was paid stays open until its end."""
    shared.limiter.hit("change", request, CHANGES)
    received = now()
    access = ledger.current(session, shared, account.id)
    subscription = access.subscription
    if not subscription or subscription.status not in RUNNING:
        raise problem(409, "no-subscription", "there is no subscription")
    if not subscription.ends_at:
        gateway.cancel_later(subscription.id)
    ledger.sync(session, gateway, account.id)
    session.commit()
    ends_at = subscription.ends_at
    page = account_page(shared)
    text = texts.cancelled(shared.settings, received, ends_at, page)
    after.add_task(shared.mailer.send, account.email, *text)
    return {"ends_at": ends_at.isoformat() if ends_at else None}


@router.post("/withdrawal", dependencies=[FromThePage])
def withdraw(
    request: Request,
    shared: Shared,
    session: DatabaseSession,
    gateway: Billing,
    account: Someone,
    after: BackgroundTasks,
) -> dict[str, Any]:
    """Ends the contract at once, within 14 days, when nothing was delivered.

    It counts from the moment that it is received, even while Stripe is away.
    """
    shared.limiter.hit("change", request, CHANGES)
    session.get(Account, account.id, with_for_update=True)
    access = ledger.current(session, shared, account.id)
    received = now()
    if not may_withdraw(access, received):
        raise problem(409, "no-withdrawal", "it is too late to withdraw")
    order, subscription = access.order, access.subscription
    assert order and subscription  # noqa: S101 - may_withdraw looked at them
    order.withdrawn_at = received
    session.commit()
    stopped = stop(session, gateway, subscription)
    send, settings = shared.mailer.send, shared.settings
    text = texts.withdrawn(settings, order, received, account_page(shared))
    after.add_task(send, account.email, *text)
    if owner := settings.mail_owner:
        note = texts.to_refund(settings, order, subscription, received, stopped)
        after.add_task(send, owner, *note)
    return {"withdrawn_at": received.isoformat()}


def account_page(shared: Shared) -> str:
    return f"{shared.settings.page_url}/#/account"


def stop(session: Session, gateway: Gateway, subscription: Subscription) -> bool:
    """Cancels at once, and says whether Stripe did it."""
    try:
        gateway.cancel_now(subscription.id)
        ledger.sync(session, gateway, subscription.account_id)
    except HTTPException:
        session.rollback()
        return False
    session.commit()
    return True


@router.post("/delivery", dependencies=[FromThePage])
def ask_delivery(
    shared: Shared, session: DatabaseSession, account: Someone, after: BackgroundTasks
) -> dict[str, Any]:
    """The customer wants the files now, and gives up the right to withdraw."""
    access = ledger.current(session, shared, account.id)
    order = access.order
    if not order or not access.opens:
        raise problem(409, "no-subscription", "there is no subscription")
    if not order.delivery_asked_at:
        order.delivery_asked_at = now()
        session.commit()
        page, asked = account_page(shared), order.delivery_asked_at
        text = texts.delivered(shared.settings, order, asked, page)
        after.add_task(shared.mailer.send, account.email, *text)
    return {}


async def raw_body(request: Request) -> bytes:
    """The bytes that were signed: read as JSON and written again, they would differ."""
    return await request.body()


@router.post("/stripe", include_in_schema=False)
def webhook(
    request: Request,
    shared: Shared,
    session: DatabaseSession,
    gateway: Billing,
    body: Annotated[bytes, Depends(raw_body)],
    after: BackgroundTasks,
) -> dict[str, Any]:
    """An event of Stripe. Nothing else opens a subscription."""
    notice = gateway.notice(body, request.headers.get("Stripe-Signature", ""))
    if not notice:
        raise problem(400, "signature", "Stripe did not sign this")
    for message in ledger.handle(session, shared, notice):
        after.add_task(shared.mailer.send, *message)
    return {}


def summary(shared: Context, access: Access) -> dict[str, Any]:
    """The subscription, for its customer."""
    subscription, order = access.subscription, access.order
    plan = shared.settings.plan_of(subscription.price_id) if subscription else None
    return {
        "state": access.state,
        "opens": access.opens,
        "until": access.until.isoformat() if access.until else None,
        "plan": plan.name if plan else None,
        "period": subscription.period if subscription else None,
        "started_at": subscription.started_at.isoformat() if subscription else None,
        "order": str(order.id) if order else None,
        "may_withdraw": may_withdraw(access, now()),
        # Whether a paid file needs the agreement of the customer first.
        "must_ask_delivery": must_ask(access),
    }


def must_ask(access: Access) -> bool:
    return access.opens and may_withdraw(access, now())
