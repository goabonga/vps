# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of pied leve, under /api/pied-leve.

The secret of a link goes in the Authorization header. The one of the coordinator opens the
event, the one of a volunteer only their own shifts.
"""

from collections import Counter
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import AfterValidator, BaseModel, Field, NaiveDatetime, model_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from vps_api.database import DatabaseSession
from vps_api.pied_leve import access, example, sheet, store
from vps_api.pied_leve.limits import Limiter, OneAtATime, Rate, problem
from vps_api.pied_leve.plan import (
    DAY,
    DAY_STARTS_AT,
    Board,
    Plan,
    Reason,
    day_minutes,
    minutes,
    obstacles,
    staff,
    violations,
)
from vps_api.pied_leve.solver import Repair, fill, repairs
from vps_bdd.models.pied_leve import Away, Event, Notice, Post, Shift, Volunteer

router = APIRouter(prefix="/api/pied-leve", tags=["pied-leve"])

NEW_EVENTS = Rate(10, 3600)
ALL_NEW_EVENTS = Rate(60, 3600)
BAD_SECRETS = Rate(30, 600)
PLANS = Rate(120, 3600)
WRITES = Rate(900, 3600)
OWN_WRITES = Rate(30, 3600)
MAX_EVENTS = 5_000
MAX_ABSENCES = 40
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
Name = Annotated[str, Field(max_length=60), Line, AfterValidator(_not_empty)]
Contact = Annotated[str, Field(max_length=sheet.CONTACT), Line]
Skills = Annotated[
    list[Annotated[str, Field(max_length=sheet.WORD), Line, AfterValidator(sheet.key)]],
    Field(max_length=sheet.MAX_LIST),
]
# On the clock of the event.
OnSite = Annotated[
    NaiveDatetime, Field(ge=datetime(2000, 1, 1), le=datetime(2101, 1, 1))
]
Ids = Annotated[list[UUID], Field(max_length=sheet.MAX_SHIFTS)]


class NewEvent(BaseModel):
    """Both sheets as they are pasted, see `sheet.py`. The rules are in minutes."""

    name: Annotated[str, Field(max_length=80), Line, AfterValidator(_not_empty)]
    contact: Contact = ""
    pause: Annotated[int, Field(ge=0, le=240)] = 30
    rest: Annotated[int, Field(ge=0, le=1440)] = 540
    day_limit: Annotated[int, Field(ge=60, le=1440)] = 480
    people: Annotated[str, Field(max_length=200_000)]
    shifts: Annotated[str, Field(max_length=200_000)]


class NewAbsence(BaseModel):
    volunteer_id: UUID
    starts_at: OnSite
    ends_at: OnSite

    @model_validator(mode="after")
    def ordered(self) -> "NewAbsence":
        if self.starts_at >= self.ends_at:
            raise ValueError("an absence ends after its start")
        return self


class Question(BaseModel):
    """now: on the clock of the event. What has started is not taken from anybody."""

    now: OnSite | None = None
    excluded: Annotated[list[UUID], Field(max_length=sheet.MAX_PEOPLE)] = []


class Change(BaseModel):
    volunteer_id: UUID
    added: Ids = []
    removed: Ids = []


class Changes(BaseModel):
    """A proposal that was accepted. It is checked again: the plan may have changed."""

    revision: int
    changes: Annotated[list[Change], Field(min_length=1, max_length=sheet.MAX_PEOPLE)]


class NewVolunteer(BaseModel):
    name: Name
    contact: Contact = ""
    skills: Skills = []


class VolunteerBody(BaseModel):
    """What can change. Without a circle, a volunteer does not need their friends."""

    contact: Contact | None = None
    skills: Skills | None = None
    standby: bool | None = None
    alone: bool = False


class NoticeBody(BaseModel):
    told: bool


class OwnAbsence(BaseModel):
    shift_id: UUID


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


def own_place(
    request: Request,
    session: DatabaseSession,
    limiter: Limits,
    authorization: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> tuple[Event, Volunteer]:
    secret = access.bearer(authorization, access.VOLUNTEER)
    found = store.volunteer_of(session, secret) if secret else None
    if found is None:
        raise refuse(limiter, request)
    if request.method != "GET":
        limiter.hit("own write", str(found[1].id), OWN_WRITES)
        # The others who change the plan wait.
        session.refresh(found[0], with_for_update=True)
    return found


Own = Annotated[tuple[Event, Volunteer], Depends(own_place)]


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


# The proposals.


def _facts(board: Board, plan: Plan, person: str) -> list[dict[str, Any]]:
    """What makes each shift given to somebody possible, with the numbers to check it."""
    one = board.people[person]
    own = [board.shifts[name] for name in plan[person]]
    before = board.plan[person]
    facts = []
    for name in sorted(
        plan[person] - before, key=lambda name: board.shifts[name].start
    ):
        shift = board.shifts[name]
        gaps = [shift.start - other.end for other in own if other.end <= shift.start]
        gaps += [other.start - shift.end for other in own if other.start >= shift.end]
        facts.append(
            {
                "shift_id": name,
                # The time without a shift, just before or just after.
                "rest": min(gaps) if gaps else None,
                "day": day_minutes(own, shift.day),
                "event": sum(other.length for other in own),
                "already_there": any(
                    board.shifts[other].day == shift.day for other in before
                ),
                "skill": shift.skill,
                "wished": shift.post in one.wishes,
                "standby": one.standby,
            }
        )
    return facts


def _proposal(board: Board, repair: Repair) -> dict[str, Any]:
    now, after = staff(board.plan), staff(repair.plan)
    return {
        "changes": [
            {
                "volunteer_id": one,
                "added": sorted(repair.plan[one] - board.plan[one]),
                "removed": sorted(board.plan[one] - repair.plan[one]),
                "facts": _facts(board, repair.plan, one),
            }
            for one in repair.changed
        ],
        "missing": repair.missing,
        "under_minimum": repair.under_minimum,
        "to_fill": repair.to_fill,
        "proven": repair.proven,
        # The posts that lend somebody without a replacement.
        "lent": sorted(
            one for one in board.shifts if after.get(one, 0) < now.get(one, 0)
        ),
    }


def _why(board: Board, shift: str, excluded: Collection[str]) -> dict[str, Any]:
    """Who could take a shift as the plan is, and what stops each of the others."""
    count: Counter[Reason] = Counter()
    able = []
    for person in board.people.values():
        if shift in board.plan[person.id]:
            continue
        reasons = obstacles(board, board.plan, person, board.shifts[shift])
        if reasons:
            count[reasons[0]] += 1
        elif person.id not in excluded:
            able.append(person)
    able.sort(key=lambda one: (not one.standby, one.name))
    return {
        "shift_id": shift,
        "free": [one.id for one in able[:12]],
        "stopped": dict(count),
    }


def _computing(opened: Coordinator, limiter: Limiter) -> tuple[Board, int]:
    """The board. The database is given back before a long computation."""
    limiter.hit("plan", str(opened.event.id), PLANS)
    board = store.content_of(opened.session, opened.event).board()
    revision = opened.event.revision
    opened.session.rollback()
    return board, revision


def solver_of(request: Request) -> OneAtATime:
    solver: OneAtATime = request.app.state.solver
    return solver


Solver = Annotated[OneAtATime, Depends(solver_of)]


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
    is_example: bool = False,
) -> str:
    if (session.scalar(select(func.count()).select_from(Event)) or 0) >= MAX_EVENTS:
        raise problem(503, "full", "no more event can be opened for now")
    secret = store.create(session, settings, sheets, is_example)
    session.commit()
    return secret


@router.post("/examples", status_code=201)
def create_example(
    request: Request, session: DatabaseSession, limiter: Limits, solver: Solver
) -> dict[str, str]:
    """Opens an invented festival, where three volunteers do not come on Saturday."""
    limiter.hit("new event", address(request), NEW_EVENTS)
    limiter.hit("new event", "", ALL_NEW_EVENTS)
    friday = example.next_friday(datetime.now(UTC).replace(tzinfo=None))
    with solver.turn():
        sheets = example.example(friday)
    settings = store.Settings(
        name=example.NAME,
        contact=example.CONTACT,
        pause=example.RULES.pause,
        rest=example.RULES.rest,
        day_limit=example.RULES.day_limit,
    )
    secret = _create(session, settings, sheets, is_example=True)
    event = store.event_of(session, secret)
    assert event  # noqa: S101
    absent = select(Volunteer.id).where(
        Volunteer.event_id == event.id, Volunteer.name.in_(example.ABSENT)
    )
    saturday = friday + timedelta(days=1, hours=6)
    for volunteer in session.scalars(absent).all():
        _set_absent(session, volunteer, saturday, saturday + timedelta(days=1))
    session.commit()
    return {"secret": secret}


@router.get("/event")
def read_event(opened: Opened) -> dict[str, Any]:
    return _state(opened)


@router.delete("/event", status_code=204)
def delete_event(opened: Opened) -> Response:
    """Deletes everything, at once."""
    opened.session.delete(opened.event)
    opened.session.commit()
    return Response(status_code=204)


def _saved(opened: Coordinator) -> dict[str, Any]:
    """After a change of the plan: the proposals made before do not hold any more."""
    opened.event.revision += 1
    opened.session.commit()
    return _state(opened)


def _set_absent(
    session: Session, volunteer: UUID, starts_at: datetime, ends_at: datetime
) -> None:
    """Replaces the absences that the new one covers."""
    session.execute(
        delete(Away).where(
            Away.volunteer_id == volunteer,
            Away.unexpected,
            Away.starts_at >= starts_at,
            Away.ends_at <= ends_at,
        )
    )
    count = select(func.count()).where(Away.volunteer_id == volunteer, Away.unexpected)
    if (session.scalar(count) or 0) >= MAX_ABSENCES:
        raise problem(422, "too_many_absences", "too many absences for one person")
    session.add(
        Away(
            volunteer_id=volunteer,
            starts_at=starts_at,
            ends_at=ends_at,
            unexpected=True,
        )
    )


@router.post("/event/absences", status_code=201)
def add_absence(body: NewAbsence, opened: Opened) -> dict[str, Any]:
    """Somebody does not come. No reason is asked, nor kept."""
    volunteer = opened.volunteer(body.volunteer_id)
    _set_absent(opened.session, volunteer.id, body.starts_at, body.ends_at)
    return _saved(opened)


@router.delete("/event/absences/{absence_id}")
def delete_absence(absence_id: UUID, opened: Opened) -> dict[str, Any]:
    """They come after all, and take their shifts back."""
    absence = opened.session.get(Away, absence_id)
    if absence is None or not absence.unexpected:
        raise problem(404, "unknown", "no such absence")
    opened.volunteer(absence.volunteer_id)
    opened.session.delete(absence)
    return _saved(opened)


@router.post("/event/repairs")
def propose_repairs(
    body: Question, opened: Opened, limiter: Limits, solver: Solver
) -> dict[str, Any]:
    """The smallest changes that cover what the absent leave. Nothing is written."""
    board, revision = _computing(opened, limiter)
    now = minutes(body.now) if body.now else None
    targets = [
        one for one in board.deserted if now is None or board.shifts[one].end > now
    ]
    excluded = {str(one) for one in body.excluded}
    found: list[Repair] = []
    if targets:
        # The days before the first absence stay as they are.
        first = min(board.shifts[one].day for one in targets)
        since = max(now or 0, first * DAY + DAY_STARTS_AT)
        with solver.turn():
            found = repairs(board, targets, since, excluded)
    return {
        "revision": revision,
        "targets": [_why(board, one, excluded) for one in targets],
        "proposals": [_proposal(board, one) for one in found],
    }


@router.post("/event/fills")
def propose_fill(
    body: Question, opened: Opened, limiter: Limits, solver: Solver
) -> dict[str, Any]:
    """Gives every free place of the plan. Nothing is written."""
    board, revision = _computing(opened, limiter)
    now = minutes(body.now) if body.now else None
    with solver.turn():
        found = fill(board, now)
    return {
        "revision": revision,
        "targets": [],
        "proposals": [_proposal(board, found)] if found.changed else [],
    }


@router.post("/event/changes")
def apply_changes(body: Changes, opened: Opened) -> dict[str, Any]:
    """Writes a proposal, unless the plan changed meanwhile or it breaks a rule."""
    if body.revision != opened.event.revision:
        raise problem(409, "changed", "the plan changed since this proposal")
    board = store.content_of(opened.session, opened.event).board()
    plan = {one: set(shifts) for one, shifts in board.plan.items()}
    changes: dict[UUID, tuple[set[UUID], set[UUID]]] = {}
    for one in body.changes:
        added, removed = set(one.added), set(one.removed)
        own = plan.get(str(one.volunteer_id))
        if (
            own is None
            or one.volunteer_id in changes
            or not added | removed
            or added & removed
            or not {str(shift) for shift in added} <= board.shifts.keys()
            or {str(shift) for shift in added} & own
            or not {str(shift) for shift in removed} <= own
        ):
            raise problem(422, "bad_change", "a change does not match the plan")
        own |= {str(shift) for shift in added}
        own -= {str(shift) for shift in removed}
        changes[one.volunteer_id] = added, removed
    after = {one: frozenset(shifts) for one, shifts in plan.items()}
    before_staff, after_staff = staff(board.plan), staff(after)
    crowded = any(
        not min(before_staff.get(one.id, 0), one.minimum)
        <= after_staff.get(one.id, 0)
        <= max(before_staff.get(one.id, 0), one.needed)
        for one in board.shifts.values()
    )
    if crowded or violations(board, after) - violations(board, board.plan):
        raise problem(422, "broken_rule", "this change breaks a rule of the event")
    store.give(opened.session, changes)
    return _saved(opened)


@router.patch("/event/notices/{notice_id}")
def mark_notice(notice_id: UUID, body: NoticeBody, opened: Opened) -> dict[str, Any]:
    """The coordinator told somebody, or did not after all."""
    notice = opened.session.get(Notice, notice_id)
    if notice is None:
        raise problem(404, "unknown", "no such notice")
    opened.volunteer(notice.volunteer_id)
    notice.told_at = datetime.now(UTC) if body.told else None
    opened.session.commit()
    return _state(opened)


@router.post("/event/volunteers", status_code=201)
def add_volunteer(body: NewVolunteer, opened: Opened) -> dict[str, Any]:
    """Somebody who offers to help, on the day."""
    session, event = opened.session, opened.event
    names = session.scalars(
        select(Volunteer.name).where(Volunteer.event_id == event.id)
    )
    known = {sheet.key(name) for name in names}
    if sheet.key(body.name) in known:
        raise problem(422, "name_twice", "somebody has this name already")
    if len(known) >= sheet.MAX_PEOPLE:
        raise problem(422, "too_many_people", "this event has too many volunteers")
    person = sheet.Volunteer(
        name=body.name,
        contact=body.contact,
        skills=[one for one in dict.fromkeys(body.skills) if one],
        standby=True,
    )
    store.add_volunteer(session, event, opened.secret, person)
    return _saved(opened)


@router.patch("/event/volunteers/{volunteer_id}")
def change_volunteer(
    volunteer_id: UUID, body: VolunteerBody, opened: Opened
) -> dict[str, Any]:
    volunteer = opened.volunteer(volunteer_id)
    if body.contact is not None:
        volunteer.contact = body.contact
    if body.skills is not None:
        volunteer.skills = [one for one in dict.fromkeys(body.skills) if one]
    if body.standby is not None:
        volunteer.standby = body.standby
    if body.alone:
        volunteer.circle = ""
    return _saved(opened)


@router.delete("/event/volunteers/{volunteer_id}")
def delete_volunteer(volunteer_id: UUID, opened: Opened) -> dict[str, Any]:
    """Forgets somebody. Their shifts become free places."""
    opened.session.delete(opened.volunteer(volunteer_id))
    opened.session.flush()
    return _saved(opened)


# The page of a volunteer: their own shifts, and nobody else.


def _own_state(session: Session, event: Event, volunteer: Volunteer) -> dict[str, Any]:
    given = store.given_to(session, volunteer.id)
    absences = session.scalars(
        select(Away).where(Away.volunteer_id == volunteer.id, Away.unexpected)
    ).all()
    notice = session.scalar(
        select(Notice)
        .where(Notice.volunteer_id == volunteer.id, Notice.seen_at.is_(None))
        .order_by(Notice.created_at.desc())
        .limit(1)
    )

    def shown(shift: Shift, post: Post) -> dict[str, Any]:
        return {
            "id": shift.id,
            "post": post.name,
            "place": post.place,
            "starts_at": _iso(shift.starts_at),
            "ends_at": _iso(shift.ends_at),
            "absent": any(
                one.starts_at < shift.ends_at and shift.starts_at < one.ends_at
                for one in absences
            ),
        }

    return {
        "event": event.name,
        "contact": event.contact,
        "name": volunteer.name,
        "expires_at": _iso(event.expires_at),
        "shifts": [shown(shift, post) for shift, post in given],
        "news": notice
        and {
            "added": notice.added,
            "removed": [
                shown(shift, post)
                for shift, post in store.shifts_of(session, notice.removed)
            ],
        },
    }


@router.get("/mine")
def read_own(own: Own, session: DatabaseSession) -> dict[str, Any]:
    return _own_state(session, *own)


@router.post("/mine/seen")
def mark_seen(own: Own, session: DatabaseSession) -> dict[str, Any]:
    """The volunteer read the change of their shifts: nobody has to call them."""
    event, volunteer = own
    session.execute(
        update(Notice)
        .where(Notice.volunteer_id == volunteer.id, Notice.seen_at.is_(None))
        .values(seen_at=func.now())
    )
    session.commit()
    return _own_state(session, event, volunteer)


@router.post("/mine/absences", status_code=201)
def add_own_absence(
    body: OwnAbsence, own: Own, session: DatabaseSession
) -> dict[str, Any]:
    """The volunteer cannot do one of their shifts. Only the coordinator can undo it."""
    event, volunteer = own
    shifts = {shift.id: shift for shift, _ in store.given_to(session, volunteer.id)}
    shift = shifts.get(body.shift_id)
    if shift is None:
        raise problem(404, "unknown", "this is not one of your shifts")
    _set_absent(session, volunteer.id, shift.starts_at, shift.ends_at)
    event.revision += 1
    session.commit()
    return _own_state(session, event, volunteer)
