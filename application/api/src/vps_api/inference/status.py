# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the page and /v1/models say of the models, and of the machines that compute them."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from vps_api.inference.catalogue import CREDIT, PRICES, TASKS, Model, start_price
from vps_api.inference.settings import Settings
from vps_bdd.models.inference import Space

WORDS = {
    "stopped": "asleep",
    "starting": "starting",
    "ready": "ready",
    "draining": "stopping",
    "stopping": "stopping",
}


def models(session: Session, settings: Settings) -> list[dict[str, Any]]:
    """The models that a customer may call now."""
    states = states_of(session)
    return [
        described(settings, model, states)
        for model in settings.catalogue.values()
        if settings.sold(model.name)
    ]


def everything(session: Session, settings: Settings) -> list[dict[str, Any]]:
    """The whole catalogue, with what has no machine yet and what waits for the owner."""
    states = states_of(session)
    return [described(settings, model, states) for model in settings.catalogue.values()]


def states_of(session: Session) -> dict[str, Space]:
    return {space.name: space for space in session.scalars(select(Space))}


def described(
    settings: Settings, model: Model, states: dict[str, Space]
) -> dict[str, Any]:
    host, space = settings.host(model.machine), states.get(model.machine)
    hardware = host.hardware if host else model.hardware
    price = host.rules.price if host else PRICES[hardware]
    if closed := settings.closed(model):
        machine = "unavailable"
    elif not settings.sold(model.name):
        machine = "on request"
    else:
        machine = WORDS[space.state] if space else "asleep"
    weights = model.weights
    return {
        "id": model.name,
        "object": "model",
        # The library of OpenAI wants a number: nobody here knows when a model was made.
        "created": 0,
        "owned_by": weights.repository.partition("/")[0] if weights else "inference",
        "inference": {
            "title": model.title,
            "task": model.task,
            "route": TASKS[model.task][0],
            "abilities": list(model.abilities),
            "context": model.context or None,
            "license": model.license,
            "attribution": model.attribution or None,
            "origin": model.origin,
            "repository": weights.repository if weights else None,
            "revision": weights.revision if weights else None,
            "megabytes": round(weights.size / 1e6) if weights else 0,
            "credits": model.price / CREDIT,
            "per": model.unit,
            # Paid by the customer whose request wakes the machine.
            "start_credits": start_price(price) / CREDIT,
            "hardware": hardware,
            "machine": machine,
            # Why it is unavailable: its licence, its terms or its data.
            "waits_for": closed or None,
            # Of the last start: None while none was measured.
            "start_seconds": space.start_seconds if space else None,
            # How it was really run. None: its engine supports it, and nobody tried.
            "tried": model.tried or None,
            "voices": model.options.get("voices"),
            "pipeline": model.options.get("pipeline"),
        },
    }
