# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""A double of Stripe, for the tests and for a trial on this machine: no money, no account.

It answers the few routes that Chevetre calls through the official library, shows a payment page
and a customer portal of its own, and signs its webhooks as https://docs.stripe.com/webhooks
says. It never calls Stripe. The shapes are the ones of the API since 2025-03-31.basil: the
period is on the item of the subscription, and a charge does not name its invoice.

    uv run --all-packages python tests/integration/stripe_double.py --port 8002 \
        --webhook http://127.0.0.1:8000/api/chevetre/stripe
"""

import argparse
import copy
import hashlib
import hmac
import html
import itertools
import json
import queue
import threading
import time
import urllib.request
from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qsl, quote

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

# They open nothing: only this program knows them.
SECRET_KEY = "sk" + "_test_chevetredouble0000"
WEBHOOK_SECRET = "whsec" + "_chevetredouble0000"
PRICES = {
    "price_month": (1900, "month"),
    "price_year": (19000, "year"),
    # Two plans, when the api sells several of them.
    "price_starter_month": (900, "month"),
    "price_starter_year": (9000, "year"),
    "price_pro_month": (2900, "month"),
    "price_pro_year": (29000, "year"),
}
DAYS = {"month": 30, "year": 365}
DAY = 24 * 3600

Object = dict[str, Any]


def signature(body: bytes, secret: str = WEBHOOK_SECRET, at: int | None = None) -> str:
    """The header Stripe-Signature."""
    moment = int(time.time()) if at is None else at
    signed = str(moment).encode() + b"." + body
    value = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    return f"t={moment},v1={value},v0={'0' * 64}"


class Double:
    """What Stripe knows, and the events that it would send."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.numbers = itertools.count(1)
        self.customers: dict[str, Object] = {}
        self.sessions: dict[str, Object] = {}
        self.subscriptions: dict[str, Object] = {}
        self.charges: dict[str, Object] = {}
        self.disputes: dict[str, Object] = {}
        self.prices = {
            name: {
                "id": name,
                "object": "price",
                "active": True,
                "currency": "eur",
                "unit_amount": amount,
                "recurring": {"interval": interval, "interval_count": 1},
            }
            for name, (amount, interval) in PRICES.items()
        }
        self.events: list[Object] = []
        self.calls: list[tuple[str, str]] = []
        self.sent: Callable[[Object], None] = lambda event: None
        # Answers 500 to every call.
        self.broken = False

    def new(self, prefix: str) -> str:
        return f"{prefix}_{next(self.numbers):06d}"

    def tell(self, kind: str, what: Object) -> Object:
        """An event holds its object as it is now, not as it will be when it arrives."""
        event = {
            "id": self.new("evt"),
            "object": "event",
            "api_version": "2026-12-16.endive",
            "created": int(time.time()),
            "livemode": False,
            "type": kind,
            "data": {"object": copy.deepcopy(what)},
        }
        self.events.append(event)
        self.sent(event)
        return event

    # What happens to a customer.

    def pay(self, session_id: str) -> Object:
        """The customer pays on the page of a session."""
        session = self.sessions[session_id]
        price = session["line_items"][0]["price"]
        start = int(time.time())
        subscription: Object = {
            "id": self.new("sub"),
            "object": "subscription",
            "customer": session["customer"],
            "status": "active",
            "start_date": start,
            "created": start,
            "cancel_at": None,
            "cancel_at_period_end": False,
            "ended_at": None,
            "metadata": session["subscription_data"].get("metadata", {}),
            "items": {"object": "list", "data": [{"id": self.new("si")}]},
        }
        self.subscriptions[subscription["id"]] = subscription
        self.put(subscription, price, start)
        self.charge(subscription)
        session.update(
            status="complete", payment_status="paid", subscription=subscription["id"]
        )
        self.tell("customer.subscription.created", subscription)
        self.tell("invoice.paid", self.invoice(subscription))
        self.tell("checkout.session.completed", session)
        return subscription

    def put(self, subscription: Object, price: str, start: int) -> None:
        """Starts a period, with a price."""
        item = subscription["items"]["data"][0]
        item["price"] = self.prices[price]
        item["current_period_start"] = start
        interval = item["price"]["recurring"]["interval"]
        item["current_period_end"] = start + DAYS[interval] * DAY

    def move(self, subscription: Object, days: float) -> None:
        """Pretends that it all happened some days ago."""
        seconds = int(days * DAY)
        item = subscription["items"]["data"][0]
        item["current_period_start"] -= seconds
        item["current_period_end"] -= seconds
        subscription["start_date"] -= seconds
        for charge in self.charges.values():
            if charge["customer"] == subscription["customer"]:
                charge["created"] -= seconds

    def invoice(self, subscription: Object) -> Object:
        price = subscription["items"]["data"][0]["price"]
        return {
            "id": self.new("in"),
            "object": "invoice",
            "customer": subscription["customer"],
            "amount_due": price["unit_amount"],
            "parent": {
                "type": "subscription_details",
                "subscription_details": {"subscription": subscription["id"]},
            },
        }

    def charge(self, subscription: Object, paid: bool = True) -> Object:
        item = subscription["items"]["data"][0]
        charge = {
            "id": self.new("ch"),
            "object": "charge",
            "customer": subscription["customer"],
            "payment_intent": self.new("pi"),
            "amount": item["price"]["unit_amount"],
            "created": item["current_period_start"] + 2,
            "paid": paid,
            "status": "succeeded" if paid else "failed",
            "refunded": False,
            "disputed": False,
        }
        self.charges[charge["id"]] = charge
        return charge

    def renew(self, subscription: Object, paid: bool = True) -> None:
        """A new period begins, now."""
        item = subscription["items"]["data"][0]
        self.put(subscription, item["price"]["id"], int(time.time()))
        self.charge(subscription, paid)
        subscription["status"] = "active" if paid else "past_due"
        name = "invoice.paid" if paid else "invoice.payment_failed"
        self.tell(name, self.invoice(subscription))
        self.tell("customer.subscription.updated", subscription)

    def recover(self, subscription: Object) -> None:
        """The missing payment succeeds."""
        self.charge(subscription)
        subscription["status"] = "active"
        self.tell("customer.subscription.updated", subscription)
        self.tell("invoice.paid", self.invoice(subscription))

    def give_up(self, subscription: Object) -> None:
        """No payment succeeded, and Stripe does not try any more."""
        subscription["status"] = "unpaid"
        self.tell("customer.subscription.updated", subscription)

    def switch(self, subscription: Object, price: str) -> None:
        """From a month to a year, or back: a new period begins at once."""
        self.put(subscription, price, int(time.time()))
        self.charge(subscription)
        self.tell("customer.subscription.updated", subscription)
        self.tell("invoice.paid", self.invoice(subscription))

    def cancel_later(self, subscription: Object, cancelled: bool = True) -> None:
        """As the portal does: Stripe may say it with one field or with the other."""
        item = subscription["items"]["data"][0]
        subscription["cancel_at"] = item["current_period_end"] if cancelled else None
        subscription["cancel_at_period_end"] = cancelled
        self.tell("customer.subscription.updated", subscription)

    def end(self, subscription: Object) -> None:
        subscription["status"] = "canceled"
        subscription["ended_at"] = int(time.time())
        self.tell("customer.subscription.deleted", subscription)

    def last_charge(self, subscription: Object) -> Object:
        return [
            one
            for one in self.charges.values()
            if one["customer"] == subscription["customer"] and one["paid"]
        ][-1]

    def refund(self, subscription: Object, whole: bool = True) -> None:
        charge = self.last_charge(subscription)
        charge["amount_refunded"] = charge["amount"] if whole else 100
        charge["refunded"] = whole
        self.tell("charge.refunded", charge)

    def dispute(self, subscription: Object, status: str = "needs_response") -> Object:
        """The bank of the customer takes the money back."""
        charge = self.last_charge(subscription)
        charge["disputed"] = True
        dispute = {
            "id": self.new("du"),
            "object": "dispute",
            "charge": charge["id"],
            "payment_intent": charge["payment_intent"],
            "status": status,
        }
        self.disputes[dispute["id"]] = dispute
        self.tell("charge.dispute.created", dispute)
        return dispute

    def close(self, dispute: Object, status: str) -> None:
        dispute["status"] = status
        self.tell("charge.dispute.closed", dispute)

    def subscription_of(self, customer: str) -> Object:
        return [
            one for one in self.subscriptions.values() if one["customer"] == customer
        ][-1]


def nested(pairs: list[tuple[str, str]]) -> Object:
    """`a[b][0]=c`, the way that the library writes its forms, to dictionaries."""
    result: Object = {}
    for name, value in pairs:
        first, *others = name.replace("]", "").split("[")
        place = result
        for key in [first, *others][:-1]:
            place = place.setdefault(key, {})
        place[[first, *others][-1]] = value
    return result


def listed(value: Object | None) -> list[Any]:
    return list((value or {}).values())


def page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(
        f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>{title}</title>
<style>body{{font:1.1rem system-ui;max-width:34rem;margin:3rem auto;padding:0 1rem}}
button{{font:inherit;padding:.6rem 1rem;margin:.3rem 0}}
.not{{background:#fd0;color:#000;padding:.6rem 1rem}}</style>
<p class="not"><strong>Test double.</strong> This is not Stripe: no money, no card.</p><h1>{title}</h1>{body}</html>"""
    )


def error(status: int, kind: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"type": kind, "message": message}}, status)


def create_app(double: Double) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    answers: dict[str, Object] = {}

    def many(objects: list[Object]) -> Object:
        # From the last one to the first one, as Stripe does.
        return {"object": "list", "data": objects[::-1], "has_more": False}

    def answer(
        method: str, path: list[str], sent: Object, query: dict[str, str]
    ) -> Any:
        match method, path:
            case "POST", ["customers"]:
                customer = {"id": double.new("cus"), "object": "customer", **sent}
                double.customers[customer["id"]] = customer
                return customer
            case "GET", ["prices", name]:
                return double.prices.get(name)
            case "POST", ["checkout", "sessions"]:
                if sent.get("customer") not in double.customers:
                    return None
                session = {
                    "id": double.new("cs_test"),
                    "object": "checkout.session",
                    "status": "open",
                    **sent,
                    "line_items": listed(sent["line_items"]),
                }
                session["url"] = f"{double.url}/pay/{session['id']}"
                double.sessions[session["id"]] = session
                return session
            case "POST", ["checkout", "sessions", name, "expire"]:
                session = double.sessions[name]
                if session["status"] != "open":
                    return error(400, "invalid_request_error", "it is not open")
                session["status"] = "expired"
                return session
            case "GET", ["subscriptions"]:
                found = [
                    one
                    for one in double.subscriptions.values()
                    if one["customer"] == query["customer"]
                ]
                return many(found)
            case "POST", ["subscriptions", name]:
                subscription = double.subscriptions[name]
                double.cancel_later(
                    subscription, sent["cancel_at_period_end"] in ("true", "True")
                )
                return subscription
            case "DELETE", ["subscriptions", name]:
                subscription = double.subscriptions[name]
                if subscription["status"] == "canceled":
                    return None
                double.end(subscription)
                return subscription
            case "GET", ["charges"]:
                found = [
                    one
                    for one in double.charges.values()
                    if one["customer"] == query["customer"]
                ]
                return many(found)
            case "GET", ["charges", name]:
                return double.charges.get(name)
            case "GET", ["disputes"]:
                found = [
                    one
                    for one in double.disputes.values()
                    if one["charge"] == query["charge"]
                ]
                return many(found)
            case "POST", ["billing_portal", "sessions"]:
                back = quote(sent["return_url"], safe="")
                return {
                    "id": double.new("bps"),
                    "object": "billing_portal.session",
                    "url": f"{double.url}/portal/{sent['customer']}?back={back}",
                }
        return None

    @app.api_route("/v1/{path:path}", methods=["GET", "POST", "DELETE"])
    async def api(path: str, request: Request) -> Response:
        body = (await request.body()).decode()
        double.calls.append((request.method, path))
        if request.headers.get("Authorization") != f"Bearer {SECRET_KEY}":
            return error(401, "invalid_request_error", "Invalid API Key provided")
        if double.broken:
            return error(500, "api_error", "broken")
        # The same request with the same key gives the same answer.
        key = request.headers.get("Idempotency-Key", "")
        if key in answers:
            return JSONResponse(answers[key])
        sent = nested(parse_qsl(body, keep_blank_values=True))
        found = answer(
            request.method, path.split("/"), sent, dict(request.query_params)
        )
        if isinstance(found, Response):
            return found
        if found is None:
            return error(404, "invalid_request_error", "no such object")
        if key:
            answers[key] = copy.deepcopy(found)
        return JSONResponse(found)

    @app.get("/pay/{name}")
    def payment(name: str) -> Response:
        session = double.sessions[name]
        if session["status"] != "open":
            return page("This page has expired", "")
        price = double.prices[session["line_items"][0]["price"]]
        assert isinstance(price["unit_amount"], int)
        assert isinstance(price["recurring"], dict)
        back = html.escape(session["cancel_url"])
        return page(
            "Test payment",
            f"""<p>€{price["unit_amount"] / 100:.2f} per
{price["recurring"]["interval"]}</p>
<form method="post"><button>Pay without money</button></form>
<p><a href="{back}">Go back without paying</a></p>""",
        )

    @app.post("/pay/{name}")
    def paid(name: str) -> Response:
        double.pay(name)
        return RedirectResponse(double.sessions[name]["success_url"], 303)

    @app.get("/portal/{customer}")
    def portal(customer: str, back: str) -> Response:
        subscription = double.subscription_of(customer)
        actions = {
            "month": "Change to the month",
            "year": "Change to the year",
            "cancel": "Cancel at the end of the period",
            "resume": "Resume",
            "fail": "Play a refused payment",
            "recover": "Play a payment that is caught up",
            "refund": "Play a refund",
            "end": "Play the end",
        }
        buttons = "".join(
            f'<div><button name="action" value="{name}">{text}</button></div>'
            for name, text in actions.items()
        )
        return page(
            "Test portal",
            f"""<p>State: {subscription["status"]}</p><form method="post">{buttons}</form>
<p><a href="{html.escape(back)}">Back to the site</a></p>""",
        )

    @app.post("/portal/{customer}")
    async def act(customer: str, back: str, request: Request) -> Response:
        action = dict(parse_qsl((await request.body()).decode())).get("action", "")
        happen(double, double.subscription_of(customer), action)
        address = f"/portal/{customer}?back={quote(back, safe='')}"
        return RedirectResponse(address, 303)

    return app


def happen(double: Double, subscription: Object, action: str) -> None:
    match action:
        case "month" | "year":
            double.switch(subscription, f"price_{action}")
        case "cancel" | "resume":
            double.cancel_later(subscription, action == "cancel")
        case "fail":
            double.renew(subscription, paid=False)
        case "recover":
            double.recover(subscription)
        case "refund":
            double.refund(subscription)
        case "end":
            double.end(subscription)


def post(webhook: str, event: Object) -> int:
    body = json.dumps(event).encode()
    headers = {
        "Content-Type": "application/json",
        "Stripe-Signature": signature(body),
    }
    request = urllib.request.Request(webhook, body, headers)  # noqa: S310
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        status: int = response.status
        return status


def send_forever(events: "queue.Queue[Object]", webhook: str) -> None:
    """Sends the events a little later, as Stripe does, and again when they are refused."""
    while True:
        event = events.get()
        for wait in (0.5, 2, 5, 10):
            time.sleep(wait)
            try:
                print(event["type"], post(webhook, event), flush=True)
                break
            except OSError as problem:
                print(event["type"], problem, flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="A double of Stripe.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8002)
    parser.add_argument("--url", help="where the browser finds its pages")
    parser.add_argument("--webhook", required=True)
    given = parser.parse_args()
    double = Double(given.url or f"http://127.0.0.1:{given.port}")
    events: queue.Queue[Object] = queue.Queue()
    double.sent = events.put
    sender = threading.Thread(
        target=send_forever, args=(events, given.webhook), daemon=True
    )
    sender.start()
    uvicorn.run(
        create_app(double), host=given.host, port=given.port, log_level="warning"
    )


if __name__ == "__main__":
    main()
