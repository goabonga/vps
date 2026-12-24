# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The settings of Chevetre, from the environment.

Without any of them, the api starts and shows its catalogue: nobody signs in, pays nor
publishes. No secret is ever part of a message.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from vps_api.chevetre.signature import public_key


@dataclass(frozen=True)
class Smtp:
    host: str
    port: int = 587
    # "starttls", "tls", or "none" for a server that is on the same machine.
    security: str = "starttls"
    user: str = ""
    password: str = field(default="", repr=False)


@dataclass(frozen=True)
class Stripe:
    secret_key: str = field(repr=False)
    # Two of them while the secret of the webhook is changed.
    webhook_secrets: tuple[str, ...] = field(repr=False)
    price_month: str
    price_year: str
    # Stripe computes the VAT.
    tax: bool = False
    # Only for tests: the address of a double.
    api_url: str = ""

    @property
    def live(self) -> bool:
        return "_live_" in self.secret_key


@dataclass(frozen=True)
class Wording:
    """What the emails say of the product that is sold."""

    brand: str = "Chevêtre"
    # What the subscription opens, at the beginning of a sentence.
    opened: str = "Your solutions"
    # What the customer asks for at once, and so gives up the right to withdraw.
    delivery: str = "the delivery of a paid solution"
    delivered: str = "the immediate delivery of the solutions of your subscription"
    # What stays when a payment is missing, then after the end.
    kept_unpaid: str = "The files that you already downloaded stay yours."
    kept: str = "The files that you downloaded stay yours, with the right to use them."
    blocked: str = "Its downloads are closed."


@dataclass(frozen=True)
class Settings:
    # The address of the page, for the links of the emails and the return from Stripe.
    page_url: str = "http://localhost:5173"
    # The other origins whose pages may call the api.
    origins: tuple[str, ...] = ()
    # Where the packages are. It is not in the repository, which is public.
    catalogue: Path = Path(".catalogue")
    # The public keys whose packages are accepted, as ssh-keygen writes them.
    signers: tuple[str, ...] = ()
    mail_from: str = "Chevetre <no-reply@localhost>"
    wording: Wording = Wording()
    # Who answers the customers, and does what the software leaves to a person.
    mail_owner: str = ""
    # Development only: the messages are written there, and sent to nobody.
    mail_directory: Path | None = None
    smtp: Smtp | None = None
    stripe: Stripe | None = None
    # In hundredths. Examples, that the owner decides.
    price_month: int = 1_900
    price_year: int = 19_000
    currency: str = "eur"
    price_note: str = "Example prices: the owner of the site has not set them yet."
    # Names the terms that the customers agree to. Empty, nobody pays.
    terms_version: str = ""
    # How long an unpaid subscription still opens the files.
    grace_days: int = 7

    @property
    def allowed_origins(self) -> frozenset[str]:
        return frozenset({origin_of(self.page_url), *self.origins})

    @property
    def signer_keys(self) -> list[bytes]:
        return [public_key(line) for line in self.signers]

    @property
    def sends_mail(self) -> bool:
        return bool(self.smtp or self.mail_directory)

    @property
    def sells(self) -> bool:
        """Payment needs Stripe, terms to agree to, and emails to confirm the contract."""
        return bool(self.stripe and self.terms_version and self.sends_mail)

    @classmethod
    def from_environment(
        cls, environment: Mapping[str, str], origins: list[str]
    ) -> "Settings":
        """Fails when a setting is wrong, so that a wrong deployment does not start."""
        if "*" in origins:
            raise ValueError(
                "CORS_ORIGINS must name the pages: * would open the accounts"
            )
        given = {name: value.strip() for name, value in environment.items()}
        get = given.get
        page_url = get("PAGE_URL") or (origins[0] if origins else cls.page_url)
        directory = get("MAIL_DIRECTORY")
        smtp = smtp_of(given)
        if smtp and directory:
            raise ValueError("SMTP_HOST and MAIL_DIRECTORY exclude each other")
        currency = get("PRICE_CURRENCY", cls.currency).lower()
        if not re.fullmatch("[a-z]{3}", currency):
            raise ValueError("PRICE_CURRENCY must have three letters")
        signers = [line for line in get("CATALOGUE_SIGNERS", "").splitlines() if line]
        settings = cls(
            page_url=page_url.rstrip("/"),
            origins=tuple(origins),
            catalogue=Path(get("CATALOGUE_DIRECTORY") or cls.catalogue),
            signers=tuple(signers),
            mail_from=get("MAIL_FROM") or cls.mail_from,
            mail_owner=get("MAIL_OWNER", ""),
            mail_directory=Path(directory) if directory else None,
            smtp=smtp,
            stripe=stripe_of(given),
            price_month=number(given, "PRICE_MONTH", cls.price_month),
            price_year=number(given, "PRICE_YEAR", cls.price_year),
            currency=currency,
            price_note=get("PRICE_NOTE", cls.price_note),
            terms_version=get("TERMS_VERSION", ""),
            grace_days=number(given, "PAYMENT_GRACE_DAYS", cls.grace_days, least=0),
        )
        origin_of(settings.page_url)
        if settings.price_year >= 12 * settings.price_month:
            raise ValueError("PRICE_YEAR must be less than twelve times PRICE_MONTH")
        if settings.signers:
            settings.signer_keys  # noqa: B018 - it checks them
        return settings


def origin_of(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError("PAGE_URL must be an address such as https://example.com")
    return f"{parts.scheme}://{parts.netloc}"


def number(
    environment: Mapping[str, str], name: str, default: int, least: int = 1
) -> int:
    value = environment.get(name)
    if not value:
        return default
    if not re.fullmatch(r"\d{1,7}", value, re.ASCII) or int(value) < least:
        raise ValueError(f"{name} must be a whole number, {least} or more")
    return int(value)


def smtp_of(environment: Mapping[str, str]) -> Smtp | None:
    host = environment.get("SMTP_HOST")
    if not host:
        return None
    if not environment.get("MAIL_FROM"):
        raise ValueError("SMTP_HOST needs MAIL_FROM")
    security = environment.get("SMTP_SECURITY") or "starttls"
    if security not in ("starttls", "tls", "none"):
        raise ValueError("SMTP_SECURITY must be starttls, tls or none")
    user = environment.get("SMTP_USER", "")
    if user and security == "none":
        raise ValueError(
            "SMTP_USER needs SMTP_SECURITY: the password would be in clear"
        )
    port = number(environment, "SMTP_PORT", 465 if security == "tls" else 587)
    return Smtp(host, port, security, user, environment.get("SMTP_PASSWORD", ""))


def stripe_of(environment: Mapping[str, str]) -> Stripe | None:
    names = (
        "STRIPE_SECRET_KEY",
        "STRIPE_WEBHOOK_SECRET",
        "STRIPE_PRICE_MONTH",
        "STRIPE_PRICE_YEAR",
    )
    values = [environment.get(name, "") for name in names]
    if not any(values):
        return None
    missing = [name for name, value in zip(names, values, strict=True) if not value]
    if missing:
        raise ValueError(
            f"{', '.join(missing)} missing: {', '.join(names)} go together"
        )
    key, secrets, month, year = values
    if not re.match("(sk|rk)_(test|live)_", key):
        raise ValueError("STRIPE_SECRET_KEY must start with sk_test_ or rk_test_")
    webhooks = tuple(one.strip() for one in secrets.split(",") if one.strip())
    if not all(one.startswith("whsec_") for one in webhooks):
        raise ValueError("STRIPE_WEBHOOK_SECRET must start with whsec_")
    if month == year:
        raise ValueError("STRIPE_PRICE_MONTH and STRIPE_PRICE_YEAR must differ")
    stripe = Stripe(
        secret_key=key,
        webhook_secrets=webhooks,
        price_month=month,
        price_year=year,
        tax=environment.get("STRIPE_TAX", "") == "true",
        api_url=environment.get("STRIPE_API_URL", "").rstrip("/"),
    )
    if stripe.live and environment.get("STRIPE_LIVE") != "true":
        raise ValueError("a live key of Stripe needs STRIPE_LIVE=true")
    if stripe.live and stripe.api_url:
        raise ValueError("STRIPE_API_URL is for tests: a live key must not go there")
    return stripe
