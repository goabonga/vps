# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The copy of the state of Stripe: when it is read again, and what the customers are told.

The events may be lost, repeated, or come in any order. So none of them is believed: each one
only says whose state to read again, while the account is locked. The last one that is handled
leaves the last state, whichever it was.
"""

from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from vps_api.chevetre import texts
from vps_api.chevetre.access import Access, access_of
from vps_api.chevetre.accounts import now
from vps_api.chevetre.context import Context
from vps_api.chevetre.gateway import Gateway, Notice
from vps_api.chevetre.limits import problem
from vps_bdd.models.chevetre import Account, Event, Order, Subscription

HANDLED = {
    "checkout.session.completed",
    "checkout.session.async_payment_succeeded",
    "checkout.session.async_payment_failed",
    "customer.subscription.created",
    "customer.subscription.updated",
    "customer.subscription.deleted",
    "customer.subscription.paused",
    "customer.subscription.resumed",
    "invoice.paid",
    "invoice.payment_failed",
    "invoice.payment_action_required",
    "invoice.upcoming",
    "charge.refunded",
    "charge.dispute.created",
    "charge.dispute.updated",
    "charge.dispute.closed",
    "charge.dispute.funds_withdrawn",
    "charge.dispute.funds_reinstated",
}
# Stripe sends an event again for 3 days, and the owner by hand for 30.
EVENT_LASTS = timedelta(days=90)
# How old a state may be once its period is over.
DOUBT = timedelta(minutes=10)

Message = tuple[str, str, str, str]


def current(session: Session, shared: Context, account: UUID) -> Access:
    """What the account opens, from the last state that was read."""
    return access_of(
        session.scalars(select(Subscription).where(Subscription.account_id == account)),
        session.scalars(select(Order).where(Order.account_id == account)),
        now(),
        timedelta(days=shared.settings.grace_days),
    )


def checked(session: Session, shared: Context, account: UUID) -> Access:
    """The same, but reads the state again when an event seems to be missing."""
    access = current(session, shared, account)
    subscription = access.subscription
    if (
        shared.gateway
        and subscription
        and access.state in ("active", "ending", "unpaid")
        and subscription.period_end < now()
        and subscription.synced_at < now() - DOUBT
    ):
        try:
            sync(session, shared.gateway, account)
            session.commit()
        except HTTPException:
            # Stripe is away: the last state counts.
            session.rollback()
        access = current(session, shared, account)
    return access


def sync(session: Session, gateway: Gateway, account_id: UUID) -> None:
    """Copies the state of Stripe. It locks the account until the caller commits.

    The lock comes before the reading: else, the older of two states could be written last.
    """
    account = session.get(
        Account, account_id, with_for_update=True, populate_existing=True
    )
    if not account or not account.stripe_customer_id:
        return
    known = {
        one.id: one
        for one in session.scalars(
            select(Subscription).where(Subscription.account_id == account.id)
        )
    }
    orders = {
        str(order.id): order
        for order in session.scalars(
            select(Order).where(Order.account_id == account.id)
        )
    }
    for state in gateway.read(account.stripe_customer_id):
        subscription = known.get(state.id)
        if not subscription:
            subscription = Subscription(id=state.id, account_id=account.id)
            session.add(subscription)
        subscription.status = state.status
        subscription.price_id = state.price
        subscription.period = state.period
        subscription.started_at = state.started_at
        subscription.period_start = state.period_start
        subscription.period_end = state.period_end
        subscription.ends_at = state.ends_at
        subscription.blocked = state.blocked
        subscription.synced_at = now()
        if state.status != "past_due":
            subscription.unpaid_since = None
        elif not subscription.unpaid_since:
            # The unpaid period began at its start, however late this is known.
            subscription.unpaid_since = state.period_start
        if order := orders.get(state.order):
            order.stripe_subscription_id = state.id
    session.flush()


def handle(session: Session, shared: Context, notice: Notice) -> list[Message]:
    """Does what an event asks for, once. Gives the emails to send.

    The event and its effect are written together: when something fails, neither is, and Stripe
    sends the event again.
    """
    gateway = shared.gateway
    assert gateway  # noqa: S101 - it is the one that read the event
    if notice.live != gateway.settings.live:
        raise problem(400, "mode", "the event is not of the mode of the key")
    if notice.type not in HANDLED:
        return []
    # The same event, at the same time, waits here for the first one.
    new = insert(Event).values(id=notice.id, type=notice.type)
    if not session.scalar(new.on_conflict_do_nothing().returning(Event.id)):
        return []
    session.execute(delete(Event).where(Event.received_at < now() - EVENT_LASTS))
    account = account_of(session, gateway, notice)
    messages: list[Message] = []
    if account:
        session.get(Account, account.id, with_for_update=True)
        before = current(session, shared, account.id)
        was = (before.state, before.opens)
        sync(session, gateway, account.id)
        after = current(session, shared, account.id)
        messages = news(shared, account.email, notice.type, was, after)
    session.commit()
    return messages


def account_of(session: Session, gateway: Gateway, notice: Notice) -> Account | None:
    """Whose event it is. None after the account was deleted, or when it is not one of ours."""
    customer = notice.customer
    if not customer and notice.charge:
        # A dispute only names its charge.
        customer = gateway.customer_of_charge(notice.charge)
    if not customer:
        return None
    query = select(Account).where(Account.stripe_customer_id == customer)
    return session.scalars(query).one_or_none()


def news(
    shared: Context, email: str, kind: str, was: tuple[str, bool], access: Access
) -> list[Message]:
    """What the customer, or the owner, must know of a change."""
    settings, order = shared.settings, access.order
    account = f"{settings.page_url}/#/account"
    state, opens = was
    messages: list[Message] = []
    subscription = access.subscription
    if access.opens and not opens and state in ("none", "ended", "withdrawn") and order:
        messages.append((email, *texts.welcome(settings, order, account)))
    if access.state == "unpaid" and state != "unpaid" and access.until:
        messages.append((email, *texts.unpaid(settings, access.until, account)))
    if access.state == "blocked" and state != "blocked" and settings.mail_owner:
        messages.append((settings.mail_owner, *texts.blocked(settings, subscription)))
    if (
        kind == "invoice.upcoming"
        and access.state == "active"
        and subscription
        and subscription.period == "year"
    ):
        end = subscription.period_end
        messages.append((email, *texts.renewal(settings, subscription, end)))
    return messages
