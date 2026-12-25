# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the inference costs, what the plans bring, and from which size it loses money.

    uv run --all-packages python spaces/costs.py [--idle 300] [--customers 20] [--team 20]

The prices of Hugging Face are those of huggingface.co/pricing on 24 December 2026. The times
are computed from the size of each model, as spaces/check.py does: nothing here was measured on
a graphics card, nor a start at Hugging Face.
"""

import argparse
import math

from vps_api.inference.catalogue import (
    CREDIT,
    MODELS_HERE,
    PRICES,
    WORTH,
    Model,
    read,
    start_price,
)

HOURS = 730
# Euros a month, credits: the plans of the documentation.
PLANS = {"Starter": (9.0, 100), "Pro": (29.0, 500)}
# How fast the weights come to a Space, in GB a second, then what an empty machine takes.
DOWNLOAD, EMPTY = 0.2, 60
# What most small models need.
SMALL = "cpu-upgrade"


def size_of(model: Model) -> float:
    """In GB."""
    return model.weights.size / 1e9 if model.weights else 0.0


def start_of(model: Model) -> float:
    """In seconds, a guess: the machine, the weights, then their loading."""
    return EMPTY + 2 * size_of(model) / DOWNLOAD


def dollars(hourly: int, seconds: float) -> float:
    """Hugging Face bills each minute that began."""
    return math.ceil(seconds / 60) * hourly / 1e6 / 60


def main() -> None:
    parser = argparse.ArgumentParser(description="The costs of the inference.")
    parser.add_argument("--idle", type=int, default=300, help="seconds before a pause")
    parser.add_argument("--customers", type=int, default=20)
    parser.add_argument("--team", type=float, default=20.0, help="dollars a month")
    parser.add_argument("--dollars", type=float, default=1.07, help="for a euro")
    parser.add_argument("--fee", type=float, default=0.022, help="part of a payment")
    parser.add_argument("--fixed-fee", type=float, default=0.25, help="euros a payment")
    given = parser.parse_args()
    credit = WORTH / 1e6

    def net(price: float) -> float:
        return float(price * (1 - given.fee) - given.fixed_fee)

    models = read([MODELS_HERE]).values()
    print("One start for one request, in dollars: what it costs, what is asked for it")
    print(f"{'model':26}{'GB':>6} {'hardware':12}{'costs':>7}{'asked':>7}{'left':>7}")
    for model in sorted(models, key=lambda one: (PRICES[one.hardware], size_of(one))):
        hourly = PRICES[model.hardware]
        size = size_of(model)
        cost = dollars(hourly, start_of(model) + given.idle)
        asked = start_price(hourly) / CREDIT * credit + model.credits * credit
        print(
            f"{model.name:26}{size:6.1f} {model.hardware:12}"
            f"{cost:7.3f}{asked:7.3f}{asked - cost:7.3f}"
        )

    print("\nSomebody keeps a machine awake, with one small request now and then")
    price, _ = PLANS["Pro"]
    for hardware, hourly in PRICES.items():
        if not hourly:
            continue
        hours = net(price) * given.dollars / (hourly / 1e6)
        always = hourly / 1e6 * HOURS / given.dollars
        print(
            f"{hardware:12} ${hourly / 1e6:.2f} an hour: a Pro is lost in {hours:.0f} h, "
            f"and a month costs {always:.0f} euros"
        )

    print("\nThe part of its time that a machine must work, for its requests to pay it")
    print("33% on a graphics card: the credits are three times what a busy one costs")
    floor = 0.05 * credit
    print(
        f"on {SMALL}, {dollars(PRICES[SMALL], 3600) / floor:.0f} small requests an hour"
    )

    half = given.customers / 2
    income = sum(half * net(price) for price, _ in PLANS.values())
    print(
        f"\n{given.customers} customers, half on each plan: {income:.0f} euros a month"
    )
    small = PRICES[SMALL] / 1e6 * HOURS
    for name, machines, hours in (
        ("4 small machines always on, no graphics card", 4, 0.0),
        ("the same, and an L4 for 2 hours a day", 4, 60.0),
        ("the same, and an L4 that never sleeps", 4, float(HOURS)),
    ):
        cost = given.team + machines * small + hours * PRICES["l4x1"] / 1e6
        spent = cost / given.dollars
        needed = [math.ceil(spent / net(price)) for price, _ in PLANS.values()]
        print(
            f"{name}: {spent:.0f} out, {income - spent:.0f} left. "
            f"Paid by {needed[0]} Starter or {needed[1]} Pro"
        )


if __name__ == "__main__":
    main()
