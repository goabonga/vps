# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of décalage.

The load curve of a house never comes here: the page reads the files and does every calculation.
"""

from fastapi import APIRouter, Response

from vps_api.database import DatabaseSession
from vps_api.decalage.grid import Grid, Strict, grid
from vps_api.decalage.tempo import TempoDays, tempo_days

router = APIRouter(prefix="/api/decalage", tags=["decalage"])


class Reference(Strict):
    grid: Grid
    tempo: TempoDays


@router.get("/reference")
def reference(session: DatabaseSession, response: Response) -> Reference:
    """The prices and the colours of the days: the same answer for everybody."""
    response.headers["Cache-Control"] = "public, max-age=3600"
    return Reference(grid=grid(), tempo=tempo_days(session))
