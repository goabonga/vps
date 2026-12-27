# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of décalage.

The load curve of a house never comes here: the page reads the files and does every calculation.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from sqlalchemy import delete, func, select

from vps_api.database import DatabaseSession
from vps_api.decalage.grid import Grid, Strict, grid
from vps_api.decalage.protection import Limiter, bearer, hash_of, new_secret
from vps_api.decalage.summary import SummaryContent, SummaryLink, SummaryView
from vps_api.decalage.tempo import TempoDays, tempo_days
from vps_bdd.models.decalage import Summary

KEPT = timedelta(days=365)
# About 100 MB in the database at most, for all the visitors.
MAX_SUMMARIES = 20_000

router = APIRouter(prefix="/api/decalage", tags=["decalage"])


class Reference(Strict):
    grid: Grid
    tempo: TempoDays


def today() -> date:
    return datetime.now(UTC).date()


@router.get("/reference")
def reference(session: DatabaseSession, response: Response) -> Reference:
    """The prices and the colours of the days: the same answer for everybody."""
    response.headers["Cache-Control"] = "public, max-age=3600"
    return Reference(grid=grid(), tempo=tempo_days(session))


def limited(request: Request) -> None:
    limiter: Limiter = request.app.state.summaries
    limiter.hit()


@router.post(
    "/summaries",
    status_code=201,
    dependencies=[Depends(limited)],
    responses={
        413: {"description": "The summary is too large"},
        429: {"description": "Too many summaries were just kept"},
        503: {"description": "No more summary can be kept"},
    },
)
def keep(
    content: SummaryContent, session: DatabaseSession, response: Response
) -> SummaryLink:
    """Keeps a summary for a year, and gives the secret that opens it."""
    response.headers["Cache-Control"] = "no-store"
    session.execute(delete(Summary).where(Summary.expires_on <= today()))
    count = session.scalar(select(func.count()).select_from(Summary)) or 0
    if count >= MAX_SUMMARIES:
        session.commit()
        raise HTTPException(503, "no more summary can be kept")
    secret = new_secret()
    expires_on = today() + KEPT
    session.add(
        Summary(
            secret_hash=hash_of(secret),
            content=content.model_dump(mode="json", by_alias=True),
            expires_on=expires_on,
        )
    )
    session.commit()
    return SummaryLink(secret=secret, expires_on=expires_on)


def secret_hash(authorization: Annotated[str | None, Header()] = None) -> bytes:
    """The same answer for a secret that is wrong, deleted or too old."""
    found = bearer(authorization)
    if found is None:
        raise HTTPException(404, "no summary for this link")
    return found


SecretHash = Annotated[bytes, Depends(secret_hash)]
NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"description": "No summary for this link"}
}


@router.get("/summary", responses=NOT_FOUND)
def read(
    found: SecretHash, session: DatabaseSession, response: Response
) -> SummaryView:
    """The summary that the secret of the Authorization header opens."""
    response.headers["Cache-Control"] = "no-store"
    summary = session.scalar(
        select(Summary).where(
            Summary.secret_hash == found, Summary.expires_on > today()
        )
    )
    if summary is None:
        raise HTTPException(404, "no summary for this link")
    return SummaryView(
        content=SummaryContent.model_validate(summary.content),
        created_on=summary.created_at.astimezone(UTC).date(),
        expires_on=summary.expires_on,
    )


@router.delete("/summary", status_code=204, responses=NOT_FOUND)
def forget(found: SecretHash, session: DatabaseSession) -> None:
    """Deletes it at once."""
    deleted = session.scalar(
        delete(Summary).where(Summary.secret_hash == found).returning(Summary.id)
    )
    session.commit()
    if deleted is None:
        raise HTTPException(404, "no summary for this link")
