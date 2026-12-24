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
    return render("sign_in", product=settings.mail_product, link=link)


def account(settings: Settings) -> str:
    return f"{settings.page_url}/#/account"


def price_of(order: Order) -> str:
    return price(order.amount, order.currency, order.period)


def welcome(settings: Settings, order: Order) -> Email:
    """The confirmation of the contract, that the customer keeps."""
    return render(
        "welcome",
        product=settings.mail_product,
        page=settings.page_url,
        link=account(settings),
        price=price_of(order),
        order=order.id,
        ordered_at=minute(order.created_at),
        terms_version=order.terms_version,
    )


def delivered(settings: Settings, order: Order, asked_at: datetime) -> Email:
    return render(
        "delivered",
        product=settings.mail_product,
        link=account(settings),
        order=order.id,
        asked_at=minute(asked_at),
    )


def unpaid(settings: Settings, until: datetime) -> Email:
    return render(
        "unpaid",
        product=settings.mail_product,
        link=account(settings),
        until=day(until),
    )


def renewal(settings: Settings, end: datetime) -> Email:
    """What the law asks to say before a contract of a year renews by itself."""
    return render(
        "renewal",
        product=settings.mail_product,
        link=f"{settings.page_url}/#/cancel",
        account=account(settings),
        price=price(settings.price_year, settings.currency, "year"),
        end=day(end),
    )


def cancelled(
    settings: Settings, received_at: datetime, ends_at: datetime | None
) -> Email:
    return render(
        "cancelled",
        product=settings.mail_product,
        link=account(settings),
        received_at=minute(received_at),
        end=f"on {day(ends_at)}"
        if ends_at
        else "at the end of the period that is paid",
    )


def withdrawn(settings: Settings, order: Order, received_at: datetime) -> Email:
    return render(
        "withdrawn",
        product=settings.mail_product,
        link=account(settings),
        price=price_of(order),
        order=order.id,
        ordered_at=minute(order.created_at),
        received_at=minute(received_at),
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
        product=settings.mail_product,
        price=price_of(order),
        order=order.id,
        subscription=subscription.id,
        received_at=minute(received_at),
        stopped=stopped,
    )


def blocked(settings: Settings, subscription: Subscription | None) -> Email:
    """For the owner."""
    return render(
        "blocked",
        product=settings.mail_product,
        subscription=subscription.id if subscription else "",
    )
