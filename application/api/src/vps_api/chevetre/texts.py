# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The emails that are sent, each with what its templates need."""

from datetime import datetime
from zoneinfo import ZoneInfo

from vps_api.chevetre.emails import Email, render
from vps_api.chevetre.settings import Settings
from vps_bdd.models.chevetre import Order, Subscription

MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]


def local(moment: datetime) -> datetime:
    return moment.astimezone(ZoneInfo("Europe/Paris"))


def day(moment: datetime) -> str:
    date = local(moment)
    return f"{date.day} {MONTHS[date.month - 1]} {date.year}"


def minute(moment: datetime) -> str:
    return f"{day(moment)} at {local(moment):%H:%M} (Paris time)"


def price(amount: int, currency: str, period: str) -> str:
    units, rest = divmod(amount, 100)
    number = f"{units}.{rest:02}" if rest else str(units)
    sign = "€" if currency == "eur" else f"{currency.upper()} "
    return f"{sign}{number} per {period}"


def sign_in(settings: Settings, link: str) -> Email:
    return render("sign_in", product=settings.wording.brand, link=link)


def welcome(settings: Settings, order: Order, account: str) -> Email:
    """The confirmation of the contract, that the customer keeps."""
    return render(
        "welcome",
        product=settings.wording.brand,
        price=price(order.amount, order.currency, order.period),
        order=order.id,
        placed=minute(order.created_at),
        terms=order.terms_version,
        site=settings.page_url,
        opened=settings.wording.opened,
        delivery=settings.wording.delivery,
        link=account,
    )


def delivered(
    settings: Settings, order: Order, asked_at: datetime, account: str
) -> Email:
    return render(
        "delivered",
        product=settings.wording.brand,
        asked=minute(asked_at),
        delivered=settings.wording.delivered,
        order=order.id,
        link=account,
    )


def unpaid(settings: Settings, until: datetime, account: str) -> Email:
    return render(
        "unpaid",
        product=settings.wording.brand,
        opened=settings.wording.opened,
        until=day(until),
        kept_unpaid=settings.wording.kept_unpaid,
        link=account,
    )


def renewal(settings: Settings, subscription: Subscription, end: datetime) -> Email:
    """What the law asks to say before a contract of a year renews by itself."""
    plan = settings.plan_of(subscription.price_id)
    yearly = plan.price_year if plan else settings.price_year
    return render(
        "renewal",
        product=settings.wording.brand,
        end=day(end),
        price=price(yearly, settings.currency, "year"),
        site=settings.page_url,
        link=f"{settings.page_url}/#/cancel",
    )


def cancelled(
    settings: Settings, received_at: datetime, ends_at: datetime | None, account: str
) -> Email:
    end = f"on {day(ends_at)}" if ends_at else "at the end of the period that is paid"
    return render(
        "cancelled",
        product=settings.wording.brand,
        received=minute(received_at),
        end=end,
        kept=settings.wording.kept,
        link=account,
    )


def withdrawn(
    settings: Settings, order: Order, received_at: datetime, account: str
) -> Email:
    return render(
        "withdrawn",
        product=settings.wording.brand,
        received=minute(received_at),
        order=order.id,
        placed=minute(order.created_at),
        price=price(order.amount, order.currency, order.period),
        link=account,
    )


def to_refund(
    settings: Settings,
    order: Order,
    subscription: Subscription,
    received_at: datetime,
    stopped: bool,
) -> Email:
    """For the owner: the software never sends money by itself."""
    return render(
        "to_refund",
        product=settings.wording.brand,
        received=minute(received_at),
        subscription=subscription.id,
        order=order.id,
        price=price(order.amount, order.currency, order.period),
        stopped=stopped,
    )


def blocked(settings: Settings, subscription: Subscription | None) -> Email:
    """For the owner."""
    return render(
        "blocked",
        product=settings.wording.brand,
        subscription=subscription.id if subscription else "",
        blocked=settings.wording.blocked,
    )
