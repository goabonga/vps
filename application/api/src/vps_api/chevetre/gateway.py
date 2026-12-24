# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What Chevetre asks Stripe, through its official library.

No card ever comes here: the customer pays on a page of Stripe, and manages the subscription on
another one. Whatever an event says, the state that counts is the one that is read here.
"""

import json
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import stripe

from vps_api.chevetre.limits import problem
from vps_api.chevetre.settings import Settings
from vps_api.chevetre.settings import Stripe as StripeSettings

logger = logging.getLogger("uvicorn.error")

TIMEOUT = 10
# How old an event may be, in seconds: the default of the library.
TOLERANCE = 300
# The payment comes a little before or after the start of the period that it pays.
MARGIN = timedelta(days=1)
# The bank took the money back, or may. An inquiry (warning_...) took nothing yet.
TAKEN_BACK = {"needs_response", "under_review", "lost"}


@dataclass(frozen=True)
class State:
    """A subscription, as Stripe describes it now."""

    id: str
    order: str
    status: str
    period: str
    started_at: datetime
    period_start: datetime
    period_end: datetime
    ends_at: datetime | None
    blocked: str | None


@dataclass(frozen=True)
class Notice:
    """What is read of an event: whose state changed. The state itself is asked."""

    id: str
    type: str
    live: bool
    customer: str | None
    charge: str | None


def moment(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


def value(text: Any) -> str:
    """An identifier, whether Stripe gives it alone or with its object."""
    return text if isinstance(text, str) else str(text["id"])


@contextmanager
def answers() -> Iterator[None]:
    """Stripe is away, or refuses: the client may try again.

    Its message is not logged: it may hold a part of the key.
    """
    try:
        yield
    except stripe.StripeError as error:
        kind, code = type(error).__name__, error.code
        logger.error("Stripe did not do it: %s %s", kind, code)
        raise problem(502, "stripe", "Stripe did not answer as expected") from error


class Gateway:
    def __init__(self, settings: StripeSettings) -> None:
        self.settings = settings
        address: Any = {"api": settings.api_url} if settings.api_url else {}
        self.client = stripe.StripeClient(
            settings.secret_key,
            base_addresses=address,
            http_client=stripe.RequestsClient(timeout=TIMEOUT),
            max_network_retries=1,
        )

    def check_price(self, period: str, amount: int, currency: str) -> str:
        """The price of Stripe for a period, which must be the one that the page shows."""
        name = {"month": self.settings.price_month, "year": self.settings.price_year}
        with answers():
            price = self.client.v1.prices.retrieve(name[period])
        every = price.recurring
        same = (
            price.active
            and price.unit_amount == amount
            and price.currency == currency
            and every is not None
            and (every.interval, every.interval_count) == (period, 1)
        )
        if not same:
            logger.error("the price %s of Stripe is not the one of the page", period)
            raise problem(409, "closed", "the prices are being changed")
        return price.id

    def new_customer(self, account: str, email: str) -> str:
        with answers():
            customer = self.client.v1.customers.create(
                {"email": email, "metadata": {"account": account}},
                {"idempotency_key": f"chevetre-customer-{account}"},
            )
        return customer.id

    def new_checkout(
        self, settings: Settings, customer: str, order: str, price: str, terms: str
    ) -> tuple[str, str]:
        """The identifier and the address of a page where the customer pays."""
        # Kept by Stripe with the invoices, after the account is deleted.
        about = {"order": order, "terms": terms}
        with answers():
            session = self.client.v1.checkout.sessions.create(
                {
                    "mode": "subscription",
                    "customer": customer,
                    "client_reference_id": order,
                    "line_items": [{"price": price, "quantity": 1}],
                    "metadata": about,
                    "subscription_data": {"metadata": about},
                    "success_url": f"{settings.page_url}/#/account/payment",
                    "cancel_url": f"{settings.page_url}/#/subscribe",
                    "locale": "en",
                    # An invoice needs the name and the address of a business.
                    "billing_address_collection": "required",
                    "tax_id_collection": {"enabled": True},
                    "customer_update": {"name": "auto", "address": "auto"},
                    "automatic_tax": {"enabled": self.settings.tax},
                },
                {"idempotency_key": f"chevetre-order-{order}"},
            )
        return session.id, session.url or ""

    def close_checkout(self, session: str) -> None:
        """So that nobody pays twice, on two pages."""
        try:
            self.client.v1.checkout.sessions.expire(session)
        except stripe.InvalidRequestError:
            # It was paid, or it is too old: what was paid is read elsewhere.
            return
        except stripe.StripeError as error:
            logger.warning("a payment page stays open: %s", type(error).__name__)

    def portal(self, settings: Settings, customer: str) -> str:
        """The address of the page of Stripe for the card, the invoices and the period."""
        with answers():
            session = self.client.v1.billing_portal.sessions.create(
                {"customer": customer, "return_url": f"{settings.page_url}/#/account"}
            )
        return session.url

    def cancel_later(self, subscription: str) -> None:
        """What was paid stays open until its end."""
        with answers():
            self.client.v1.subscriptions.update(
                subscription, {"cancel_at_period_end": True}
            )

    def cancel_now(self, subscription: str) -> None:
        with answers():
            try:
                self.client.v1.subscriptions.cancel(subscription)
            except stripe.InvalidRequestError:
                # Already cancelled: this is what was asked.
                if self.status(subscription) != "canceled":
                    raise

    def status(self, subscription: str) -> str:
        found = self.client.v1.subscriptions.retrieve(subscription)
        return str(found.status)

    def customer_of_charge(self, charge: str) -> str | None:
        with answers():
            customer = self.client.v1.charges.retrieve(charge).customer
        return value(customer) if customer else None

    def read(self, customer: str) -> list[State]:
        """All the subscriptions of a customer, the ones that ended included."""
        with answers():
            subscriptions = self.client.v1.subscriptions.list(
                {"customer": customer, "status": "all", "limit": 100}
            ).data
            if not subscriptions:
                return []
            charges = self.client.v1.charges.list(
                {"customer": customer, "limit": 100}
            ).data
            return [self.describe(one, charges) for one in subscriptions]

    def describe(
        self, subscription: stripe.Subscription, charges: list[stripe.Charge]
    ) -> State:
        # Since 2025-03-31.basil, the period is the one of the item.
        item: Any = subscription["items"]["data"][0]
        start, end = moment(item.current_period_start), moment(item.current_period_end)
        ends_at = subscription.cancel_at
        if not ends_at and subscription.cancel_at_period_end:
            ends_at = item.current_period_end
        return State(
            id=subscription.id,
            order=subscription.metadata.to_dict().get("order", ""),
            status=subscription.status,
            period=item.price.recurring.interval,
            started_at=moment(subscription.start_date),
            period_start=start,
            period_end=end,
            ends_at=moment(ends_at) if ends_at else None,
            blocked=self.blocked(start, charges),
        )

    def blocked(self, start: datetime, charges: list[stripe.Charge]) -> str | None:
        """Whether the money of the current period was given back.

        A part of it given back closes nothing: it is a gesture of the owner.
        """
        paid = [
            charge
            for charge in charges
            if charge.paid and moment(charge.created) >= start - MARGIN
        ]
        if any(charge.disputed and self.taken_back(charge.id) for charge in paid):
            return "dispute"
        if paid and all(charge.refunded for charge in paid):
            return "refund"
        return None

    def taken_back(self, charge: str) -> bool:
        disputes = self.client.v1.disputes.list({"charge": charge}).data
        return any(dispute.status in TAKEN_BACK for dispute in disputes)

    def notice(self, body: bytes, header: str) -> Notice | None:
        """The event of a webhook, None unless Stripe signed these very bytes, just now."""
        if not any(signed(body, header, one) for one in self.settings.webhook_secrets):
            return None
        try:
            event = json.loads(body)
            about = event["data"]["object"]
            customer, charge = about.get("customer"), about.get("charge")
            return Notice(
                id=str(event["id"]),
                type=str(event["type"]),
                live=bool(event["livemode"]),
                customer=value(customer) if customer else None,
                charge=value(charge) if charge else None,
            )
        except (ValueError, KeyError, TypeError, AttributeError):
            return None


def signed(body: bytes, header: str, secret: str) -> bool:
    try:
        stripe.WebhookSignature.verify_header(body, header, secret, TOLERANCE)
    except (stripe.SignatureVerificationError, ValueError):
        return False
    return True
