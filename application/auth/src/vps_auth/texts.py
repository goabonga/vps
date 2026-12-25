# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The emails that are sent, each with what its templates need."""

from vps_auth.emails import Email, render
from vps_auth.settings import Settings


def sign_up(settings: Settings, link: str) -> Email:
    return render("sign_up", product=settings.product_name, link=link)


def known_address(settings: Settings) -> Email:
    link = f"{settings.issuer}/sign-in"
    return render("known_address", product=settings.product_name, link=link)


def left_address(settings: Settings, days: int) -> Email:
    link = f"{settings.issuer}/recover"
    return render("left_address", product=settings.product_name, link=link, days=days)


def recovery(settings: Settings, link: str, days: int) -> Email:
    return render("recovery", product=settings.product_name, link=link, days=days)


def new_address(settings: Settings, link: str) -> Email:
    return render("new_address", product=settings.product_name, link=link)


def taken_address(settings: Settings) -> Email:
    return render("taken_address", product=settings.product_name)


def removed_address(settings: Settings, moment: str) -> Email:
    return render("removed_address", product=settings.product_name, moment=moment)


def closed_address(
    settings: Settings, moment: str, removed: bool = False, administrator: bool = False
) -> Email:
    """administrator: they ended it, and not who is signed in."""
    return render(
        "closed_address",
        product=settings.product_name,
        moment=moment,
        removed=removed,
        administrator=administrator,
    )


def waiting_address(settings: Settings, moment: str) -> Email:
    product = settings.product_name
    return render("waiting_address", product=product, moment=moment)


def notice(
    settings: Settings, what: str, moment: str, days: int, waits: bool = False
) -> Email:
    return render(
        "notice",
        product=settings.product_name,
        link=f"{settings.issuer}/recover",
        what=what,
        moment=moment,
        days=days,
        waits=waits,
    )


def attacked(settings: Settings, moment: str, known: bool) -> Email:
    """known: the right password was typed."""
    product = settings.product_name
    return render("attacked", product=product, moment=moment, known=known)


def administration(
    settings: Settings, what: str, who: str, moment: str, address: str
) -> Email:
    return render(
        "administration",
        product=settings.product_name,
        link=f"{settings.issuer}/account",
        what=what,
        who=who,
        moment=moment,
        address=address,
    )


def invitation(settings: Settings, link: str) -> Email:
    return render("invitation", product=settings.product_name, link=link)


def deleted(settings: Settings) -> Email:
    return render("deleted", product=settings.product_name)
