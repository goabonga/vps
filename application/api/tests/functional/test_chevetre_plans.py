# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Several plans, each with its prices at Stripe."""

import json
from typing import Any

import pytest

from vps_api.chevetre.settings import Plan, Settings, Stripe

YOU = "you@customer.example"
PLANS = tuple(
    Plan(
        name=name,
        title=name.title(),
        price_month=price,
        price_year=10 * price,
        credits=credits,
        per_minute=60,
        stripe_month=f"price_{name}_month",
        stripe_year=f"price_{name}_year",
    )
    for name, price, credits in (("starter", 900, 200), ("pro", 2900, 1500))
)


@pytest.fixture
def shop_of_plans(shop: Any) -> Any:
    shop.changes["plans"] = PLANS
    return shop


def order(client: Any, plan: str, period: str, amount: int) -> Any:
    body = {
        "plan": plan,
        "period": period,
        "amount": amount,
        "terms_version": "2026-12-24",
        "accepts_terms": True,
        "as_business": False,
    }
    return client.post("/api/chevetre/checkout", json=body)


@pytest.mark.parametrize(
    ("plan", "period", "amount"), [("starter", "month", 900), ("pro", "year", 29000)]
)
def test_the_customer_gets_the_plan_that_was_paid(
    shop_of_plans: Any, plan: str, period: str, amount: int
) -> None:
    client = shop_of_plans.customer(YOU)
    answer = order(client, plan, period, amount)
    assert answer.status_code == 200, answer.text
    double = shop_of_plans.till.double
    double.pay(answer.json()["url"].rpartition("/")[2])
    shop_of_plans.till.deliver_all(client)
    subscription = client.get("/api/chevetre/account").json()["subscription"]
    assert (subscription["plan"], subscription["period"]) == (plan, period)


def test_the_plan_follows_a_change_on_the_page_of_stripe(shop_of_plans: Any) -> None:
    client = shop_of_plans.customer(YOU)
    double = shop_of_plans.till.double
    paid = double.pay(
        order(client, "starter", "month", 900).json()["url"].rpartition("/")[2]
    )
    double.switch(paid, "price_pro_month")
    shop_of_plans.till.deliver_all(client)
    subscription = client.get("/api/chevetre/account").json()["subscription"]
    assert subscription["plan"] == "pro"


@pytest.mark.parametrize(("plan", "amount"), [("", 1900), ("other", 900), ("pro", 900)])
def test_only_a_plan_at_its_price_is_sold(
    shop_of_plans: Any, plan: str, amount: int
) -> None:
    client = shop_of_plans.customer(YOU)
    assert order(client, plan, "month", amount).status_code == 409


GOOD = {
    "name": "starter",
    "title": "Starter",
    "price_month": 900,
    "price_year": 9000,
    "credits": 200,
    "per_minute": 60,
}
STRIPE = {"STRIPE_SECRET_KEY": "sk_test_1", "STRIPE_WEBHOOK_SECRET": "whsec_1"}


def test_the_plans_come_from_the_environment() -> None:
    settings = Settings.from_environment({"PLANS": json.dumps([GOOD])}, [])
    assert settings.offer("starter", "year") == (9000, "")
    assert settings.offer("", "month") is None
    assert settings.plan_of("") is None
    ids = {"stripe_month": "price_1", "stripe_year": "price_2"}
    sold = Settings.from_environment(
        {"PLANS": json.dumps([{**GOOD, **ids}]), **STRIPE}, []
    )
    assert isinstance(sold.stripe, Stripe)
    plan = sold.plan_of("price_2")
    assert plan and plan.name == "starter"
    assert sold.plan_of("") is None


@pytest.mark.parametrize(
    "plans",
    [
        "nonsense",
        "{}x",
        json.dumps([{**GOOD, "price_year": 10800}]),
        json.dumps([{**GOOD, "credits": 0}]),
        json.dumps([{**GOOD, "credits": "200"}]),
        json.dumps([{**GOOD, "name": "A plan"}]),
        json.dumps([{**GOOD, "color": "red"}]),
        json.dumps([{"name": "starter"}]),
        json.dumps([GOOD, GOOD]),
    ],
)
def test_a_wrong_plan_does_not_start(plans: str) -> None:
    with pytest.raises(ValueError, match="PLANS"):
        Settings.from_environment({"PLANS": plans}, [])


def test_a_plan_without_its_prices_is_not_sold() -> None:
    with pytest.raises(ValueError, match="PLANS"):
        Settings.from_environment({"PLANS": json.dumps([GOOD]), **STRIPE}, [])
