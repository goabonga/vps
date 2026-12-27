# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The two links of a building: one that writes, and one for the co-owners, that only reads."""

from fastapi import APIRouter

from vps_api.building_log import access
from vps_api.building_log.access import Writing
from vps_api.database import DatabaseSession

router = APIRouter()


@router.post("/building/link")
def renew_link(building: Writing, session: DatabaseSession) -> dict[str, str]:
    """Another secret: the previous link opens nothing any more."""
    secret, building.editor_hash = access.new_secret(access.EDITOR)
    session.commit()
    return {"secret": secret}


@router.post("/building/reader")
def renew_reader(building: Writing, session: DatabaseSession) -> dict[str, str]:
    """A link that only lets read. The previous one opens nothing any more."""
    secret, building.reader_hash = access.new_secret(access.READER)
    session.commit()
    return {"secret": secret}


@router.delete("/building/reader", status_code=204)
def close_reader(building: Writing, session: DatabaseSession) -> None:
    building.reader_hash = None
    session.commit()
