# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What a subscription opens, from the last state that was read from Stripe."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from vps_bdd.models.chevetre import Order, Subscription

# Stripe renews about an hour after the end of a period, and may be late to say it.
RENEWAL = timedelta(days=2)
# The law counts fourteen days from the day after the contract.
WITHDRAWAL = timedelta(days=15)
# Stripe still expects money for them: another one cannot be bought meanwhile.
RUNNING = {"active", "trialing", "past_due", "unpaid", "paused"}


@dataclass(frozen=True)
class Access:
    """state, for the page:

    - none: there was never a subscription;
    - active: it renews by itself;
    - ending: it was cancelled, and stays open until its end;
    - unpaid: a payment is missing. It stays open for a few days, then closes;
    - blocked: its payment was refunded, or disputed;
    - withdrawn: the customer withdrew from the contract;
    - ended: it is over.
    """

    state: str
    opens: bool = False
    # Until when it is open, or when it renews.
    until: datetime | None = None
    subscription: Subscription | None = None
    order: Order | None = None


def one(
    subscription: Subscription, order: Order | None, now: datetime, grace: timedelta
) -> Access:
    def access(state: str, opens: bool, until: datetime | None) -> Access:
        return Access(state, opens, until, subscription, order)

    status, end = subscription.status, subscription.period_end
    if order and order.withdrawn_at:
        return access("withdrawn", False, None)
    if status not in RUNNING:
        return access("ended", False, subscription.ends_at)
    if subscription.blocked:
        return access("blocked", False, None)
    if status in ("active", "trialing"):
        if subscription.ends_at:
            opens = now < subscription.ends_at
            return access("ending" if opens else "ended", opens, subscription.ends_at)
        return access("active", now < end + RENEWAL, end)
    if status == "past_due" and subscription.unpaid_since:
        until = subscription.unpaid_since + grace
        return access("unpaid", now < until, until)
    return access("unpaid", False, None)


def access_of(
    subscriptions: Iterable[Subscription],
    orders: Iterable[Order],
    now: datetime,
    grace: timedelta,
) -> Access:
    """The best of the subscriptions of an account: the open one, else the last one."""
    of = {order.stripe_subscription_id: order for order in orders}
    found = [
        one(each, of.get(each.id), now, grace)
        for each in subscriptions
        # Its first payment did not succeed: it never began.
        if not each.status.startswith("incomplete")
    ]
    return max(
        found,
        key=lambda access: (
            access.opens,
            access.subscription.started_at if access.subscription else now,
        ),
        default=Access("none"),
    )


def may_withdraw(access: Access, now: datetime) -> bool:
    """Whether the customer may still withdraw, and be paid back: nothing was delivered."""
    subscription, order = access.subscription, access.order
    return bool(
        subscription
        and order
        and access.state != "ended"
        and order.withdrawn_at is None
        and order.delivery_asked_at is None
        and now < subscription.started_at + WITHDRAWAL
    )
