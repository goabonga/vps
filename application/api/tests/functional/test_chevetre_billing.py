# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests of the subscription, with the double of Stripe over HTTP."""

import itertools
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from vps_bdd.models.chevetre import Account, Event, Order, Subscription

YOU = "you@customer.example"
ROUTE = "/api/chevetre/stripe"


def subscription_of(client: TestClient) -> dict[str, Any]:
    answer = client.get("/api/chevetre/account")
    assert answer.status_code == 200, answer.text
    found: dict[str, Any] = answer.json()["subscription"]
    return found


def state_of(client: TestClient) -> tuple[str, bool]:
    subscription = subscription_of(client)
    return subscription["state"], subscription["opens"]


def subjects(mailbox: Any, to: str = YOU) -> list[str]:
    return [message["Subject"] for message in mailbox.messages(to)][1:]


# Paying.


def test_only_the_webhook_opens_the_subscription(shop: Any, mailbox: Any) -> None:
    client = shop.customer(YOU)
    assert state_of(client) == ("none", False)

    shop.pay(client)
    # The customer is back on the page, and the events are not there yet.
    assert state_of(client) == ("none", False)

    shop.till.deliver_all(client)
    subscription = subscription_of(client)
    assert (subscription["state"], subscription["opens"]) == ("active", True)
    assert subscription["period"] == "month"
    # One confirmation, whatever the number of events.
    assert subjects(mailbox) == ["Your Chevêtre subscription is open"]
    text = mailbox.text(mailbox.messages(YOU)[-1])
    assert "€19 per month" in text
    assert subscription["order"] in text


def test_the_order_keeps_what_was_agreed(
    shop: Any, sessions: sessionmaker[Session]
) -> None:
    client, subscription = shop.subscriber(YOU, "year")

    with sessions() as session:
        order = session.scalars(select(Order)).one()
    assert (order.period, order.amount, order.currency) == ("year", 19000, "eur")
    assert order.terms_version == "2026-12-24"
    assert not order.as_business
    assert order.stripe_subscription_id == subscription["id"]
    # Stripe keeps it too, after the account is gone.
    assert subscription["metadata"] == {
        "order": str(order.id),
        "terms": "2026-12-24",
    }


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"amount": 100}, 409),
        ({"terms_version": "2020-01-01"}, 409),
        ({"accepts_terms": False}, 422),
        ({"period": "week"}, 422),
    ],
)
def test_the_customer_agrees_to_the_real_price_and_terms(
    shop: Any, change: dict[str, Any], status: int
) -> None:
    client = shop.customer(YOU)
    body = {
        "period": "month",
        "amount": 1900,
        "terms_version": "2026-12-24",
        "accepts_terms": True,
        "as_business": True,
    }

    answer = client.post("/api/chevetre/checkout", json={**body, **change})

    assert answer.status_code == status
    assert shop.till.double.sessions == {}


@pytest.mark.parametrize(
    "change", [{"unit_amount": 2900}, {"currency": "usd"}, {"active": False}]
)
def test_a_price_of_stripe_that_differs_from_the_page_is_not_sold(
    shop: Any, change: dict[str, Any]
) -> None:
    shop.till.double.prices["price_month"].update(change)

    assert shop.order(shop.customer(YOU)).status_code == 409


def test_two_prices_that_were_exchanged_are_not_sold(shop: Any) -> None:
    prices = shop.till.double.prices
    prices["price_month"]["recurring"]["interval"] = "year"

    assert shop.order(shop.customer(YOU)).status_code == 409


def test_nobody_pays_twice(shop: Any) -> None:
    client = shop.customer(YOU)
    first = shop.order(client).json()["url"].rpartition("/")[2]
    shop.order(client)
    sessions = shop.till.double.sessions
    # The former page cannot be paid any more.
    assert sessions[first]["status"] == "expired"
    assert len(shop.till.double.customers) == 1

    shop.pay(client)
    # Even while no event came.
    answer = shop.order(client)
    assert answer.status_code == 409
    assert answer.json()["detail"]["code"] == "subscribed"


def test_nothing_is_sold_without_the_settings(shop: Any, api_of: Any) -> None:
    closed = api_of.signed_in(YOU)
    assert shop.order(closed).json()["detail"]["code"] == "closed"
    assert closed.post(ROUTE, content=b"{}").status_code == 409

    without_terms = api_of.signed_in(YOU, stripe=shop.till.settings)
    assert shop.order(without_terms).json()["detail"]["code"] == "closed"


def test_the_failure_of_stripe_is_told_without_the_key(
    shop: Any, caplog: pytest.LogCaptureFixture
) -> None:
    client = shop.customer(YOU)
    shop.till.double.broken = True

    answer = shop.order(client)

    assert answer.status_code == 502
    assert shop.till.module.SECRET_KEY not in answer.text + caplog.text


# The webhook.


def test_a_forged_event_is_refused(shop: Any, sessions: sessionmaker[Session]) -> None:
    client = shop.customer(YOU)
    shop.pay(client)
    event = shop.till.double.events[0]
    body = json.dumps(event).encode()
    sign = shop.till.module.signature

    headers = [
        None,
        "",
        "t=1,v1=0",
        sign(body, secret="whsec" + "_another"),
        # The signature of other bytes: a space is enough.
        sign(body + b" "),
        # A former event, that somebody kept.
        sign(body, at=int(datetime.now(UTC).timestamp()) - 3600),
        # The scheme that Stripe uses for its tests.
        sign(body).replace("v1=", "v2="),
    ]
    for header in headers:
        given = {} if header is None else {"Stripe-Signature": header}
        answer = client.post(ROUTE, content=body, headers=given)
        assert answer.status_code == 400, header

    assert state_of(client) == ("none", False)
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Event)) == 0


@pytest.mark.parametrize(
    "body", [b"", b"{}", b"[]", b"null", b"\xff", b'{"object": "event"}', b"0" * 1000]
)
def test_a_signed_nonsense_is_refused(shop: Any, body: bytes) -> None:
    signature = shop.till.module.signature(body)

    answer = shop.visitor().post(
        ROUTE, content=body, headers={"Stripe-Signature": signature}
    )

    assert answer.status_code == 400


def test_the_secret_of_the_webhook_can_be_changed(shop: Any, api_of: Any) -> None:
    """Both are accepted for a while, as Stripe allows."""
    settings = shop.till.settings
    both = ("whsec" + "_next", *settings.webhook_secrets)
    shop.changes["stripe"] = replace(settings, webhook_secrets=both)

    client, _ = shop.subscriber(YOU)

    assert state_of(client) == ("active", True)


def test_an_event_of_the_other_mode_is_refused(shop: Any) -> None:
    client = shop.customer(YOU)
    shop.pay(client)

    event = {**shop.till.double.events[0], "livemode": True}

    assert shop.till.deliver(client, event).status_code == 400
    assert state_of(client) == ("none", False)


def test_an_event_sent_again_does_nothing_more(shop: Any, mailbox: Any) -> None:
    client = shop.customer(YOU)
    shop.pay(client)
    event = shop.till.double.events[0]
    assert shop.till.deliver(client, event).status_code == 200
    calls = len(shop.till.double.calls)

    for _ in range(3):
        assert shop.till.deliver(client, event).status_code == 200

    assert len(shop.till.double.calls) == calls
    assert len(subjects(mailbox)) == 1


def test_an_event_that_comes_twice_at_once_counts_once(
    shop: Any, mailbox: Any, sessions: sessionmaker[Session]
) -> None:
    client = shop.customer(YOU)
    shop.pay(client)
    event = shop.till.double.events[0]

    with ThreadPoolExecutor(4) as pool:
        answers = pool.map(
            lambda _: shop.till.deliver(shop.visitor(), event).status_code, range(4)
        )
        assert set(answers) == {200}

    assert len(subjects(mailbox)) == 1
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Event)) == 1


def test_every_order_of_the_events_leaves_the_same_state(
    shop: Any, sessions: sessionmaker[Session]
) -> None:
    client = shop.customer(YOU)
    subscription = shop.pay(client)
    double = shop.till.double
    double.cancel_later(subscription)
    double.end(subscription)
    events = {event["type"]: event for event in double.events}
    kinds = ["created", "updated", "deleted"]

    for order in itertools.permutations(kinds):
        with sessions.begin() as session:
            session.query(Event).delete()
            session.query(Subscription).delete()
        for kind in order:
            event = events[f"customer.subscription.{kind}"]
            assert shop.till.deliver(client, event).status_code == 200
            # The event that says "active" comes last, and opens nothing.
            assert state_of(client) == ("ended", False)


def test_events_handled_together_leave_the_last_state(shop: Any) -> None:
    client = shop.customer(YOU)
    subscription = shop.pay(client)
    for _ in range(3):
        shop.till.double.cancel_later(subscription)
        shop.till.double.cancel_later(subscription, False)
    shop.till.double.end(subscription)

    def deliver(event: Any) -> int:
        code: int = shop.till.deliver(shop.visitor(), event).status_code
        return code

    with ThreadPoolExecutor(4) as pool:
        assert set(pool.map(deliver, shop.till.double.events)) == {200}

    assert state_of(client) == ("ended", False)


def test_an_event_that_failed_is_handled_when_it_comes_again(shop: Any) -> None:
    client = shop.customer(YOU)
    shop.pay(client)
    event = shop.till.double.events[0]

    shop.till.double.broken = True
    assert shop.till.deliver(client, event).status_code == 502
    assert state_of(client) == ("none", False)

    shop.till.double.broken = False
    assert shop.till.deliver(client, event).status_code == 200
    assert state_of(client) == ("active", True)


def test_the_event_of_a_stranger_is_accepted_and_ignored(shop: Any) -> None:
    """Else, Stripe would send it again for three days."""
    double = shop.till.double
    event = double.tell("customer.subscription.updated", {"customer": "cus_other"})
    other = double.tell("product.created", {"id": "prod_1"})

    client = shop.visitor()
    assert shop.till.deliver(client, event).status_code == 200
    assert shop.till.deliver(client, other).status_code == 200


# What happens later.


def test_a_missing_payment_closes_after_a_few_days(shop: Any, mailbox: Any) -> None:
    client, subscription = shop.subscriber(YOU)
    double = shop.till.double

    double.renew(subscription, paid=False)
    shop.till.deliver_all(client)
    assert state_of(client) == ("unpaid", True)
    assert subjects(mailbox)[1:] == ["The payment of your Chevêtre subscription failed"]


def test_a_payment_that_is_missing_for_long_is_not_forgiven(shop: Any) -> None:
    """The days count from the start of the unpaid period, however late it is known."""
    client, subscription = shop.subscriber(YOU)
    shop.till.double.renew(subscription, paid=False)
    shop.till.double.move(subscription, 8)
    shop.till.deliver_all(client)

    assert state_of(client) == ("unpaid", False)


def test_the_missing_payment_is_dated(
    shop: Any, sessions: sessionmaker[Session]
) -> None:
    client, subscription = shop.subscriber(YOU)
    shop.till.double.renew(subscription, paid=False)
    shop.till.deliver_all(client)

    with sessions.begin() as session:
        long_ago = datetime.now(UTC) - timedelta(days=8)
        session.execute(update(Subscription).values(unpaid_since=long_ago))
    assert state_of(client) == ("unpaid", False)

    shop.till.double.recover(subscription)
    shop.till.deliver_all(client)
    assert state_of(client) == ("active", True)


def test_a_subscription_that_stripe_gave_up_is_closed(shop: Any) -> None:
    client, subscription = shop.subscriber(YOU)
    shop.till.double.renew(subscription, paid=False)
    shop.till.double.give_up(subscription)
    shop.till.deliver_all(client)

    assert state_of(client) == ("unpaid", False)


def test_a_cancelled_subscription_stays_open_until_its_end(
    shop: Any, mailbox: Any
) -> None:
    client, subscription = shop.subscriber(YOU)

    answer = client.post("/api/chevetre/cancellation")

    assert answer.status_code == 200
    end = subscription["items"]["data"][0]["current_period_end"]
    assert datetime.fromisoformat(answer.json()["ends_at"]).timestamp() == end
    assert state_of(client) == ("ending", True)
    assert subjects(mailbox)[-1] == "Your cancellation is recorded"

    shop.till.double.end(subscription)
    shop.till.deliver_all(client)
    assert state_of(client) == ("ended", False)
    # Another one can be bought.
    assert shop.order(client).status_code == 200


def test_the_end_of_a_cancelled_subscription_needs_no_event(
    shop: Any, sessions: sessionmaker[Session]
) -> None:
    client, _ = shop.subscriber(YOU)
    client.post("/api/chevetre/cancellation")
    shop.till.double.broken = True
    with sessions.begin() as session:
        ago = datetime.now(UTC) - timedelta(minutes=1)
        session.execute(update(Subscription).values(ends_at=ago, period_end=ago))

    assert state_of(client) == ("ended", False)


@pytest.mark.parametrize("field", ["cancel_at", "cancel_at_period_end"])
def test_both_ways_to_cancel_of_stripe_are_read(shop: Any, field: str) -> None:
    client, subscription = shop.subscriber(YOU)
    shop.till.double.cancel_later(subscription)
    subscription.update({"cancel_at": None, "cancel_at_period_end": False})
    item = subscription["items"]["data"][0]
    subscription[field] = item["current_period_end"] if field == "cancel_at" else True
    shop.till.deliver_all(client)

    assert state_of(client) == ("ending", True)


def test_a_refund_closes_the_subscription(shop: Any, mailbox: Any) -> None:
    client, subscription = shop.subscriber(YOU)

    shop.till.double.refund(subscription, whole=False)
    shop.till.deliver_all(client)
    assert state_of(client) == ("active", True)

    shop.till.double.refund(subscription)
    shop.till.deliver_all(client)
    assert state_of(client) == ("blocked", False)
    (note,) = mailbox.messages("owner@shop.example")
    assert subscription["id"] in mailbox.text(note)


def test_the_refund_of_a_former_period_closes_nothing(shop: Any) -> None:
    client, subscription = shop.subscriber(YOU)
    double = shop.till.double
    former = double.last_charge(subscription)
    double.move(subscription, 30)
    double.renew(subscription)
    former["refunded"] = True
    double.tell("charge.refunded", former)
    shop.till.deliver_all(client)

    assert state_of(client) == ("active", True)


def test_a_dispute_closes_until_it_is_won(shop: Any) -> None:
    client, subscription = shop.subscriber(YOU)
    double = shop.till.double

    inquiry = double.dispute(subscription, "warning_needs_response")
    shop.till.deliver_all(client)
    assert state_of(client) == ("active", True)

    double.close(inquiry, "needs_response")
    shop.till.deliver_all(client)
    assert state_of(client) == ("blocked", False)

    double.close(inquiry, "won")
    shop.till.deliver_all(client)
    assert state_of(client) == ("active", True)


def test_a_month_becomes_a_year_and_back(shop: Any) -> None:
    client, subscription = shop.subscriber(YOU)

    for period in ("year", "month"):
        shop.till.double.switch(subscription, f"price_{period}")
        shop.till.deliver_all(client)
        found = subscription_of(client)
        assert (found["period"], found["opens"]) == (period, True)


def test_a_lost_event_is_made_up_for(
    shop: Any, sessions: sessionmaker[Session]
) -> None:
    """The renewal was not told: the state is read again when it is in doubt."""
    client, subscription = shop.subscriber(YOU)
    ago = datetime.now(UTC) - timedelta(days=3)
    with sessions.begin() as session:
        session.execute(update(Subscription).values(period_end=ago, synced_at=ago))

    shop.till.double.broken = True
    assert state_of(client) == ("active", False)
    shop.till.double.broken = False
    assert state_of(client) == ("active", True)


def test_the_renewal_of_a_year_is_announced(shop: Any, mailbox: Any) -> None:
    double = shop.till.double
    client, subscription = shop.subscriber(YOU, "year")
    double.tell("invoice.upcoming", double.invoice(subscription))
    shop.till.deliver_all(client)
    assert "renews on" in subjects(mailbox)[-1]

    other, monthly = shop.subscriber("month@customer.example")
    double.tell("invoice.upcoming", double.invoice(monthly))
    shop.till.deliver_all(other)
    assert len(subjects(mailbox, "month@customer.example")) == 1


def test_the_portal_is_the_one_of_the_customer(shop: Any) -> None:
    nobody = shop.customer("nobody@customer.example")
    assert nobody.post("/api/chevetre/portal").status_code == 409

    client, subscription = shop.subscriber(YOU)
    url = client.post("/api/chevetre/portal").json()["url"]
    assert f"/portal/{subscription['customer']}?" in url


# Withdrawing.


def test_a_customer_withdraws_before_the_delivery(shop: Any, mailbox: Any) -> None:
    client, subscription = shop.subscriber(YOU)
    assert subscription_of(client)["may_withdraw"]

    assert client.post("/api/chevetre/withdrawal").status_code == 200

    assert subscription["status"] == "canceled"
    assert state_of(client) == ("withdrawn", False)
    assert subjects(mailbox)[-1] == "Your withdrawal is recorded"
    (note,) = mailbox.messages("owner@shop.example")
    assert "€19 per month" in mailbox.text(note)
    assert "did not answer" not in mailbox.text(note)


def test_a_withdrawal_counts_even_while_stripe_is_away(shop: Any, mailbox: Any) -> None:
    client, subscription = shop.subscriber(YOU)
    shop.till.double.broken = True

    assert client.post("/api/chevetre/withdrawal").status_code == 200

    assert state_of(client) == ("withdrawn", False)
    (note,) = mailbox.messages("owner@shop.example")
    assert "did not answer" in mailbox.text(note)


def test_the_delivery_ends_the_right_to_withdraw(shop: Any, mailbox: Any) -> None:
    client, _ = shop.subscriber(YOU)

    assert client.post("/api/chevetre/delivery").status_code == 200

    found = subscription_of(client)
    assert not found["may_withdraw"]
    assert not found["must_ask_delivery"]
    assert client.post("/api/chevetre/withdrawal").status_code == 409
    assert subjects(mailbox)[-1].startswith("Delivery asked for")
    # Asking again changes nothing.
    client.post("/api/chevetre/delivery")
    assert len(subjects(mailbox)) == 2


def test_after_fourteen_days_nobody_withdraws(
    shop: Any, sessions: sessionmaker[Session]
) -> None:
    client, _ = shop.subscriber(YOU)
    with sessions.begin() as session:
        ago = datetime.now(UTC) - timedelta(days=16)
        session.execute(update(Subscription).values(started_at=ago))

    found = subscription_of(client)

    assert not found["may_withdraw"]
    # And the files need no other agreement.
    assert not found["must_ask_delivery"]
    assert client.post("/api/chevetre/withdrawal").status_code == 409


# Between customers.


def test_a_customer_only_changes_its_own_subscription(
    shop: Any, sessions: sessionmaker[Session]
) -> None:
    client, _ = shop.subscriber(YOU)
    other, _ = shop.subscriber("other@customer.example")

    other.post("/api/chevetre/cancellation")
    other.post("/api/chevetre/withdrawal")

    assert state_of(other) == ("withdrawn", False)
    assert state_of(client) == ("active", True)
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Account)) == 2


@pytest.mark.parametrize(
    "path", ["checkout", "portal", "cancellation", "withdrawal", "delivery"]
)
def test_a_visitor_or_another_site_changes_nothing(shop: Any, path: str) -> None:
    client, _ = shop.subscriber(YOU)

    assert shop.visitor().post(f"/api/chevetre/{path}").status_code == 401
    client.headers["Origin"] = "https://evil.example"
    assert client.post(f"/api/chevetre/{path}").status_code == 403
