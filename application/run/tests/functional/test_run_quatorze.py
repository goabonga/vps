# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Functional tests: a real worker deletes the kitchens that nobody opens."""

from datetime import date, timedelta
from typing import Any

import redis
from sqlalchemy import select

from vps_bdd.engine import create_engine, create_sessions
from vps_bdd.models.quatorze import (
    EXAMPLE_KEPT,
    KEPT,
    Ingredient,
    Kitchen,
    Part,
    Recipe,
)

DAY = timedelta(days=1)


def test_the_worker_deletes_the_abandoned_kitchens(
    stack: Any, database_url: str
) -> None:
    """When it starts, without being asked."""
    sessions = create_sessions(create_engine({"DATABASE_URL": database_url}))
    # A day of margin: the clocks may be on two sides of midnight.
    ages = {
        "used": (timedelta(0), False),
        "yearly": (KEPT - DAY, False),
        "abandoned": (KEPT + 2 * DAY, False),
        "example": (EXAMPLE_KEPT - DAY, True),
        "old example": (EXAMPLE_KEPT + 2 * DAY, True),
    }
    with sessions.begin() as session:
        for name, (age, example) in ages.items():
            kitchen = Kitchen(
                name=name,
                secret_hash=name.encode(),
                example=example,
                opened_on=date.today() - age,
            )
            session.add(kitchen)
            session.flush()
            salt = Ingredient(
                kitchen_id=kitchen.id, name="s", key="s", contains=[], traces=[]
            )
            dish = Recipe(
                kitchen_id=kitchen.id, name="d", dish=True, traces=[], review_causes=[]
            )
            session.add_all([salt, dish])
            session.flush()
            session.add(
                Part(
                    kitchen_id=kitchen.id,
                    recipe_id=dish.id,
                    position=0,
                    ingredient_id=salt.id,
                )
            )

    stack.start_redis()
    stack.wait_for_redis(redis.Redis(port=stack.port))
    worker = stack.start_worker(
        {
            "REDIS_URL": f"redis://127.0.0.1:{stack.port}/0",
            "DATABASE_URL": database_url,
        }
    )

    def names() -> set[str]:
        with sessions() as session:
            return set(session.scalars(select(Kitchen.name)))

    kept = {"used", "yearly", "example"}
    assert stack.eventually(lambda: names() == kept), (names(), worker.read())
