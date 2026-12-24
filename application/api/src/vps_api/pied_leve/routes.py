# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of pied leve, under /api/pied-leve.

The secret of a link goes in the Authorization header. The one of the coordinator opens the
event.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vps_api.database import DatabaseSession
from vps_api.pied_leve import access, sheet, store
from vps_api.pied_leve.limits import Limiter, Rate, problem
from vps_api.pied_leve.plan import (
    violations,
)
from vps_bdd.models.pied_leve import Event, Volunteer

router = APIRouter(prefix="/api/pied-leve", tags=["pied-leve"])

NEW_EVENTS = Rate(10, 3600)
ALL_NEW_EVENTS = Rate(60, 3600)
BAD_SECRETS = Rate(30, 600)
WRITES = Rate(900, 3600)
MAX_EVENTS = 5_000
FAR = timedelta(days=400)


def _line(text: str) -> str:
    """A text on one line, without the characters that nobody sees."""
    line = " ".join(text.split())
    if not line.isprintable():
        raise ValueError("invisible characters are not accepted")
    return line


def _not_empty(text: str) -> str:
    if not text:
        raise ValueError("a text is needed")
    return text


Line = AfterValidator(_line)
Contact = Annotated[str, Field(max_length=sheet.CONTACT), Line]


class NewEvent(BaseModel):
    """Both sheets as they are pasted, see `sheet.py`. The rules are in minutes."""

    name: Annotated[str, Field(max_length=80), Line, AfterValidator(_not_empty)]
    contact: Contact = ""
    pause: Annotated[int, Field(ge=0, le=240)] = 30
    rest: Annotated[int, Field(ge=0, le=1440)] = 540
    day_limit: Annotated[int, Field(ge=60, le=1440)] = 480
    people: Annotated[str, Field(max_length=200_000)]
    shifts: Annotated[str, Field(max_length=200_000)]


def limiter_of(request: Request) -> Limiter:
    limiter: Limiter = request.app.state.limiter
    return limiter


Limits = Annotated[Limiter, Depends(limiter_of)]


def address(request: Request) -> str:
    return request.client.host if request.client else ""


def refuse(limiter: Limiter, request: Request) -> Exception:
    limiter.hit("bad secret", address(request), BAD_SECRETS)
    return problem(401, "unknown_link", "this link opens nothing")


class Coordinator:
    """The event that the secret of the request opens."""

    def __init__(
        self,
        request: Request,
        session: DatabaseSession,
        limiter: Limits,
        authorization: Annotated[str | None, Header(include_in_schema=False)] = None,
    ) -> None:
        secret = access.bearer(authorization, access.COORDINATOR)
        writes = request.method != "GET"
        event = store.event_of(session, secret, lock=writes) if secret else None
        if event is None or secret is None:
            raise refuse(limiter, request)
        if writes:
            limiter.hit("write", str(event.id), WRITES)
        self.event, self.secret, self.session = event, secret, session

    def volunteer(self, identifier: UUID) -> Volunteer:
        found = self.session.get(Volunteer, identifier)
        if found is None or found.event_id != self.event.id:
            raise problem(404, "unknown", "no such volunteer")
        return found


Opened = Annotated[Coordinator, Depends()]


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat(timespec="minutes") if moment else None


def _state(opened: Coordinator) -> dict[str, Any]:
    """The whole event, as the coordinator sees it."""
    content = store.content_of(opened.session, opened.event)
    board = content.board()
    away: dict[UUID, list[dict[str, Any]]] = {}
    for one in content.away:
        away.setdefault(one.volunteer_id, []).append(
            {
                "id": one.id,
                "starts_at": _iso(one.starts_at),
                "ends_at": _iso(one.ends_at),
                "unexpected": one.unexpected,
            }
        )
    event = opened.event
    return {
        "name": event.name,
        "contact": event.contact,
        "rules": {
            "pause": event.pause,
            "rest": event.rest,
            "day_limit": event.day_limit,
        },
        "revision": event.revision,
        "expires_at": _iso(event.expires_at),
        "posts": [
            {"id": one.id, "name": one.name, "place": one.place, "skill": one.skill}
            for one in content.posts
        ],
        "shifts": [
            {
                "id": one.id,
                "post_id": one.post_id,
                "starts_at": _iso(one.starts_at),
                "ends_at": _iso(one.ends_at),
                "needed": one.needed,
                "minimum": one.minimum,
            }
            for one in content.shifts
        ],
        "volunteers": [
            {
                "id": one.id,
                "name": one.name,
                "contact": one.contact,
                "skills": one.skills,
                "circle": one.circle,
                "wishes": one.wishes,
                "refuses": one.refuses,
                "standby": one.standby,
                "secret": access.secret_of(one.id, opened.secret),
                "away": away.get(one.id, []),
                "shifts": sorted(content.given.get(one.id, ())),
            }
            for one in content.volunteers
        ],
        "notices": [
            {
                "id": one.id,
                "volunteer_id": one.volunteer_id,
                "added": one.added,
                "removed": one.removed,
                "created_at": _iso(one.created_at),
                "told_at": _iso(one.told_at),
                "seen_at": _iso(one.seen_at),
            }
            for one in content.notices
        ],
        "deserted": board.deserted,
        "broken": [
            {"rule": rule, "about": about}
            for rule, about in sorted(violations(board, board.plan))
        ],
    }


@router.post("/events", status_code=201)
def create_event(
    body: NewEvent, request: Request, session: DatabaseSession, limiter: Limits
) -> dict[str, str]:
    """Opens an event from two sheets. The secret is only given once."""
    limiter.hit("new event", address(request), NEW_EVENTS)
    limiter.hit("new event", "", ALL_NEW_EVENTS)
    try:
        sheets = sheet.read_sheets(body.people, body.shifts)
    except sheet.SheetError as error:
        lines = [vars(one) for one in error.problems]
        raise problem(422, "sheets", str(error), problems=lines) from error
    now = datetime.now(UTC).replace(tzinfo=None)
    ends = [one.ends_at for one in sheets.shifts]
    if max(ends) < now - timedelta(days=1):
        raise problem(422, "over", "this event is over")
    if max(ends) > now + FAR:
        raise problem(422, "too_far", "this event is more than a year away")
    settings = store.Settings(
        name=body.name,
        contact=body.contact,
        pause=body.pause,
        rest=body.rest,
        day_limit=body.day_limit,
    )
    return {"secret": _create(session, settings, sheets)}


def _create(
    session: Session,
    settings: store.Settings,
    sheets: sheet.Sheets,
) -> str:
    if (session.scalar(select(func.count()).select_from(Event)) or 0) >= MAX_EVENTS:
        raise problem(503, "full", "no more event can be opened for now")
    secret = store.create(session, settings, sheets)
    session.commit()
    return secret


@router.get("/event")
def read_event(opened: Opened) -> dict[str, Any]:
    return _state(opened)


@router.delete("/event", status_code=204)
def delete_event(opened: Opened) -> Response:
    """Deletes everything, at once."""
    opened.session.delete(opened.event)
    opened.session.commit()
    return Response(status_code=204)
