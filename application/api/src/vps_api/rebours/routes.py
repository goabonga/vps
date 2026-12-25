# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of rebours, under /api/rebours.

A plan is opened by the secret of its link, in the Authorization header. Each answer holds the
plan and everything that is computed from it.
"""

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Request
from pydantic import Field
from sqlalchemy.orm import Session

from vps_api.database import DatabaseSession
from vps_api.limits import Limiter, Rate, problem
from vps_api.rebours import store
from vps_api.rebours.calculation import TooLarge
from vps_api.rebours.catalog import CROPS, window_of
from vps_api.rebours.example import example
from vps_api.rebours.plan import Farm, Model, Plan
from vps_api.rebours.report import report
from vps_bdd.models.rebours import CropPlan

router = APIRouter(prefix="/api/rebours", tags=["rebours"])

NEW_PLANS = Rate(30, 3600)
ALL_NEW_PLANS = Rate(300, 3600)
BAD_SECRETS = Rate(30, 600)
# The page saves by itself, a moment after each change.
WRITES = Rate(1500, 3600)
READS = Rate(1500, 3600)


class Revised(Model):
    """The plan, and the revision that the page had read."""

    revision: Annotated[int, Field(ge=1, lt=2**31 - 1)]
    plan: Plan


def limiter_of(request: Request) -> Limiter:
    limiter: Limiter = request.app.state.limiter
    return limiter


Limits = Annotated[Limiter, Depends(limiter_of)]


def address(request: Request) -> str:
    return request.client.host if request.client else ""


def current_plan(
    request: Request,
    session: DatabaseSession,
    limiter: Limits,
    authorization: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> CropPlan:
    secret = store.hash_in(authorization)
    kept = store.find(session, secret) if secret else None
    if kept is None:
        limiter.hit("bad secret", address(request), BAD_SECRETS)
        raise problem(401, "unknown_link", "this link opens nothing")
    reading = request.method == "GET"
    limiter.hit(
        "read" if reading else "write", str(kept.id), READS if reading else WRITES
    )
    return kept


CurrentPlan = Annotated[CropPlan, Depends(current_plan)]


def _computed(plan: Plan) -> dict[str, Any]:
    try:
        return report(plan, datetime.now(UTC).date())
    except TooLarge:
        message = "this promise asks for too many beds, is a figure wrong?"
        raise problem(422, "promise_too_large", message) from None


def _view(kept: CropPlan, plan: Plan, result: dict[str, Any]) -> dict[str, Any]:
    return {
        "revision": kept.revision,
        "deleted_on": store.expiry(kept).isoformat(),
        "plan": plan.model_dump(mode="json"),
        "result": result,
    }


def _create(
    request: Request, session: Session, limiter: Limiter, plan: Plan
) -> dict[str, Any]:
    limiter.hit("new plan", address(request), NEW_PLANS)
    limiter.hit("new plan", "everybody", ALL_NEW_PLANS)
    result = _computed(plan)
    secret, kept = store.create(session, plan)
    return {"secret": secret, **_view(kept, plan, result)}


@router.get("/crops")
def crops(
    last_frost: Literal["04-10", "04-20", "04-30", "05-10"] = "04-20",
    first_frost: Literal["10-10", "10-20", "10-30", "11-10"] = "10-30",
) -> list[dict[str, Any]]:
    """The vegetables and what is assumed of them, with the source of each value."""
    return [
        {
            "id": crop.id,
            "yield_grams": crop.yield_grams,
            "days": crop.usual_days,
            "days_range": crop.days,
            "nursery": crop.nursery,
            "hold": crop.hold,
            "store": crop.store,
            "continuous": crop.continuous,
            "portion": crop.portion,
            "window": window_of(crop, last_frost, first_frost),
            "yield_source": crop.yield_source,
        }
        for crop in CROPS.values()
    ]


@router.post("/plans", status_code=201)
def new_plan(
    farm: Farm, request: Request, session: DatabaseSession, limiter: Limits
) -> dict[str, Any]:
    """Creates a plan. Its secret is only given here."""
    return _create(request, session, limiter, Plan(farm=farm))


@router.post("/plans/example", status_code=201)
def new_example(
    request: Request, session: DatabaseSession, limiter: Limits
) -> dict[str, Any]:
    """Creates the plan of an invented farm, in the middle of its season."""
    return _create(request, session, limiter, example(datetime.now(UTC).date()))


@router.get("/plan")
def read_plan(kept: CurrentPlan) -> dict[str, Any]:
    """The plan of the link, and what it gives."""
    plan = Plan.model_validate(kept.content)
    return _view(kept, plan, _computed(plan))


@router.put("/plan", responses={409: {"description": "Changed by another page"}})
def write_plan(
    body: Revised, kept: CurrentPlan, session: DatabaseSession
) -> dict[str, Any]:
    """Replaces the plan of the link. What cannot be computed is not kept."""
    result = _computed(body.plan)
    if not store.replace(session, kept, body.plan, body.revision):
        raise problem(409, "changed", "another page changed this plan")
    return _view(kept, body.plan, result)


@router.delete("/plan", status_code=204)
def delete_plan(kept: CurrentPlan, session: DatabaseSession) -> None:
    """Deletes the plan, at once and for good."""
    session.delete(kept)
    session.commit()
