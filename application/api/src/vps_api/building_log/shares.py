# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The lots of a building, and the keys that share its expenses between them."""

from collections.abc import Sequence
from typing import Annotated, Any

from fastapi import APIRouter
from pydantic import Field

from vps_api.building_log.access import Reading, Writing
from vps_api.building_log.limits import problem
from vps_api.building_log.texts import Body, Identifier, Name
from vps_api.database import DatabaseSession
from vps_bdd.models.building_log import Building

router = APIRouter()

MAX_LOTS = 50
MAX_KEYS = 12
MAX_SHARE = 10_000_000

Share = Annotated[int, Field(strict=True, ge=0, le=MAX_SHARE)]


class Numbered(Body):
    # Nothing for a new one: the api gives it a number.
    id: Identifier | None = None
    name: Name


class LotBody(Numbered):
    pass


class KeyBody(Numbered):
    # What the co-ownership rules say that the shares add up to.
    total: Annotated[int, Field(strict=True, ge=1, le=MAX_SHARE)]
    # One for each lot, in the same order.
    shares: Annotated[list[Share], Field(max_length=MAX_LOTS)]


class SharesBody(Body):
    lots: Annotated[list[LotBody], Field(max_length=MAX_LOTS)]
    keys: Annotated[list[KeyBody], Field(max_length=MAX_KEYS)]


def check(body: SharesBody) -> None:
    """The names tell the lots apart, and each key has a share for each lot."""
    groups: tuple[Sequence[Numbered], ...] = (body.lots, body.keys)
    for items in groups:
        names = [item.name.casefold() for item in items]
        numbers = [item.id for item in items if item.id is not None]
        if len(set(names)) < len(names) or len(set(numbers)) < len(numbers):
            raise problem(422, "same_name", "two lots or two keys have the same name")
    if any(len(key.shares) != len(body.lots) for key in body.keys):
        raise problem(422, "missing_share", "each key needs a share for each lot")


def numbers_of(body: SharesBody) -> list[int | None]:
    items: list[Numbered] = [*body.lots, *body.keys]
    return [item.id for item in items]


@router.get("/shares")
def read_shares(opened: Reading) -> dict[str, Any]:
    """A key whose shares do not add up to its total cannot share anything yet."""
    building = opened.building
    return {
        "lots": building.lots,
        "keys": [{**key, "sum": sum(key["shares"])} for key in building.keys],
    }


@router.put("/shares", status_code=204)
def write_shares(body: SharesBody, building: Writing, session: DatabaseSession) -> None:
    """All of them at once. What was already shared does not change."""
    check(body)
    known = {item["id"] for item in (*building.lots, *building.keys)}
    if not set(numbers_of(body)) <= {None, *known}:
        raise problem(409, "changed", "somebody else changed the lots")
    building.lots = [
        {"id": lot.id or _number(building), "name": lot.name} for lot in body.lots
    ]
    building.keys = [
        {**key.model_dump(), "id": key.id or _number(building)} for key in body.keys
    ]
    session.commit()


def _number(building: Building) -> int:
    building.next_id += 1
    return building.next_id - 1
