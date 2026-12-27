# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""A building and its links."""

from typing import Any

from fastapi import APIRouter, Request
from sqlalchemy.orm import Session

from vps_api.building_log import access
from vps_api.building_log.access import Reading, Writing
from vps_api.building_log.limits import Rate, hit
from vps_api.building_log.texts import Body, Name
from vps_api.database import DatabaseSession
from vps_bdd.models.building_log import Building

router = APIRouter()

# For everybody together: behind the gateway, the api does not know who calls.
CREATIONS = Rate(300, 3600)


class BuildingBody(Body):
    name: Name


def create(
    request: Request, session: Session, name: str, example: bool = False
) -> tuple[Building, dict[str, str]]:
    """A new building, and the answer that holds its secret. The caller commits."""
    hit(request, "create", "", CREATIONS)
    access.purge(session)
    access.check_room(session)
    secret, hashed = access.new_secret(access.EDITOR)
    building = Building(
        name=name,
        example=example,
        editor_hash=hashed,
        created_at=access.now(),
        used_at=access.now(),
        lots=[],
        keys=[],
        next_id=1,
    )
    session.add(building)
    session.flush()
    return building, {"secret": secret}


@router.post("/buildings", status_code=201)
def create_building(
    body: BuildingBody, request: Request, session: DatabaseSession
) -> dict[str, str]:
    """The secret of the link is only given here."""
    _, answer = create(request, session, body.name)
    session.commit()
    return answer


@router.get("/building")
def read_building(opened: Reading) -> dict[str, Any]:
    building = opened.building
    return {
        "name": building.name,
        "example": building.example,
        "editor": opened.editor,
        "expires_on": access.expires_on(building),
    }


@router.put("/building", status_code=204)
def rename_building(
    body: BuildingBody, building: Writing, session: DatabaseSession
) -> None:
    building.name = body.name
    session.commit()


@router.delete("/building", status_code=204)
def delete_building(building: Writing, session: DatabaseSession) -> None:
    """At once and for good, with everything that it holds."""
    session.delete(building)
    session.commit()
