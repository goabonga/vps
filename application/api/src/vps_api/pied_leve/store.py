# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Reads and writes the events in the database."""

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import Select, delete, func, select
from sqlalchemy.orm import Session

from vps_api.pied_leve import access, sheet
from vps_api.pied_leve.plan import Board, Person, Rules, minutes
from vps_api.pied_leve.plan import Shift as Hours
from vps_bdd.models.pied_leve import (
    Assignment,
    Away,
    Event,
    Notice,
    Post,
    Shift,
    Volunteer,
)

KEPT_AFTER = timedelta(days=14)
EXAMPLE_KEPT = timedelta(days=2)


@dataclass(frozen=True)
class Settings:
    name: str
    contact: str
    pause: int
    rest: int
    day_limit: int


@dataclass
class Content:
    """Everything of an event."""

    event: Event
    posts: list[Post]
    shifts: list[Shift]
    volunteers: list[Volunteer]
    away: list[Away]
    given: dict[UUID, set[UUID]]
    notices: list[Notice]

    def board(self) -> Board:
        """The same for the solver, which knows no database."""
        posts = {post.id: post for post in self.posts}
        away: dict[UUID, list[Away]] = {}
        for one in self.away:
            away.setdefault(one.volunteer_id, []).append(one)

        def spans(volunteer: UUID, unexpected: bool) -> tuple[tuple[int, int], ...]:
            return tuple(
                (minutes(one.starts_at), minutes(one.ends_at))
                for one in away.get(volunteer, [])
                if one.unexpected == unexpected
            )

        shifts = [
            Hours(
                id=str(one.id),
                post=posts[one.post_id].name,
                start=minutes(one.starts_at),
                end=minutes(one.ends_at),
                needed=one.needed,
                minimum=one.minimum,
                skill=posts[one.post_id].skill,
            )
            for one in self.shifts
        ]
        people = [
            Person(
                id=str(one.id),
                name=one.name,
                skills=frozenset(one.skills),
                circle=one.circle,
                wishes=frozenset(one.wishes),
                refuses=frozenset(one.refuses),
                standby=one.standby,
                away=spans(one.id, False),
                absences=spans(one.id, True),
            )
            for one in self.volunteers
        ]
        event = self.event
        return Board(
            {one.id: one for one in shifts},
            {one.id: one for one in people},
            {str(one): frozenset(map(str, own)) for one, own in self.given.items()},
            Rules(event.pause, event.rest, event.day_limit),
        )


def event_of(session: Session, secret: str, lock: bool = False) -> Event | None:
    """The event that a coordinator opens. With lock, the others who write wait."""
    query = select(Event).where(
        Event.secret_hash == access.hash_of(secret), Event.expires_at > func.now()
    )
    return session.scalar(query.with_for_update() if lock else query)


def volunteer_of(session: Session, secret: str) -> tuple[Event, Volunteer] | None:
    query = (
        select(Event, Volunteer)
        .join(Volunteer, Volunteer.event_id == Event.id)
        .where(Volunteer.secret_hash == access.hash_of(secret))
        .where(Event.expires_at > func.now())
    )
    row = session.execute(query).first()
    return (row[0], row[1]) if row else None


def content_of(session: Session, event: Event) -> Content:
    mine = select(Volunteer.id).where(Volunteer.event_id == event.id)
    given: dict[UUID, set[UUID]] = {}
    pairs = select(Assignment).where(Assignment.volunteer_id.in_(mine))
    for one in session.scalars(pairs):
        given.setdefault(one.volunteer_id, set()).add(one.shift_id)

    def all_of[T](query: Select[T]) -> list[T]:
        return list(session.scalars(query))

    return Content(
        event,
        all_of(select(Post).where(Post.event_id == event.id).order_by(Post.name)),
        all_of(
            select(Shift)
            .join(Post)
            .where(Post.event_id == event.id)
            .order_by(Shift.starts_at, Post.name, Shift.id)
        ),
        all_of(
            select(Volunteer)
            .where(Volunteer.event_id == event.id)
            .order_by(Volunteer.name)
        ),
        all_of(
            select(Away).where(Away.volunteer_id.in_(mine)).order_by(Away.starts_at)
        ),
        given,
        all_of(
            select(Notice)
            .where(Notice.volunteer_id.in_(mine))
            .order_by(Notice.created_at.desc(), Notice.id)
        ),
    )


def given_to(session: Session, volunteer: UUID) -> list[tuple[Shift, Post]]:
    mine = select(Assignment.shift_id).where(Assignment.volunteer_id == volunteer)
    return shifts_of(session, session.scalars(mine).all())


def shifts_of(session: Session, some: Collection[UUID]) -> list[tuple[Shift, Post]]:
    query = select(Shift, Post).join(Post).where(Shift.id.in_(some))
    rows = session.execute(query.order_by(Shift.starts_at, Post.name))
    return [(row[0], row[1]) for row in rows]


def add_volunteer(
    session: Session, event: Event, secret: str, person: sheet.Volunteer
) -> Volunteer:
    identifier = uuid4()
    volunteer = Volunteer(
        id=identifier,
        event_id=event.id,
        secret_hash=access.hash_of(access.secret_of(identifier, secret)),
        name=person.name,
        contact=person.contact,
        skills=person.skills,
        circle=person.circle,
        wishes=person.wishes,
        refuses=person.refuses,
        standby=person.standby,
    )
    session.add(volunteer)
    # The models have no relationship: what the others name goes first.
    session.flush()
    for starts_at, ends_at in person.away:
        session.add(
            Away(
                volunteer_id=identifier,
                starts_at=starts_at,
                ends_at=ends_at,
                unexpected=False,
            )
        )
    return volunteer


def create(
    session: Session, settings: Settings, sheets: sheet.Sheets, example: bool = False
) -> str:
    """Writes an event, and gives the secret of its coordinator."""
    secret = access.new_secret()
    ends_at = max(one.ends_at for one in sheets.shifts)
    now = datetime.now(UTC)
    event = Event(
        id=uuid4(),
        secret_hash=access.hash_of(secret),
        name=settings.name,
        contact=settings.contact,
        pause=settings.pause,
        rest=settings.rest,
        day_limit=settings.day_limit,
        revision=1,
        expires_at=(
            now + EXAMPLE_KEPT if example else ends_at.replace(tzinfo=UTC) + KEPT_AFTER
        ),
    )
    session.add(event)
    session.flush()
    posts = {
        post.name: Post(
            id=uuid4(),
            event_id=event.id,
            name=post.name,
            place=post.place,
            skill=post.skill,
        )
        for post in sheets.posts
    }
    session.add_all(posts.values())
    session.flush()
    people = {
        one.name: add_volunteer(session, event, secret, one) for one in sheets.people
    }
    rows = [
        (
            Shift(
                id=uuid4(),
                post_id=posts[row.post].id,
                starts_at=row.starts_at,
                ends_at=row.ends_at,
                needed=row.needed,
                minimum=row.minimum,
            ),
            row.team,
        )
        for row in sheets.shifts
    ]
    session.add_all(shift for shift, _ in rows)
    session.flush()
    session.add_all(
        Assignment(volunteer_id=people[name].id, shift_id=shift.id)
        for shift, team in rows
        for name in team
    )
    return secret


def give(
    session: Session,
    changes: Mapping[UUID, tuple[Collection[UUID], Collection[UUID]]],
) -> None:
    """Gives and takes back shifts, and notes whom to tell."""
    for volunteer, (added, removed) in changes.items():
        session.execute(
            delete(Assignment).where(
                Assignment.volunteer_id == volunteer, Assignment.shift_id.in_(removed)
            )
        )
        session.add_all(
            Assignment(volunteer_id=volunteer, shift_id=shift) for shift in added
        )
        waiting = session.scalar(
            select(Notice).where(
                Notice.volunteer_id == volunteer,
                Notice.told_at.is_(None),
                Notice.seen_at.is_(None),
            )
        )
        if waiting is None:
            session.add(
                Notice(
                    volunteer_id=volunteer,
                    added=sorted(added),
                    removed=sorted(removed),
                )
            )
            continue
        # Nobody was told yet: only the difference counts.
        before, after = set(waiting.added), set(waiting.removed)
        waiting.added = _without(before, removed, added, after)
        waiting.removed = _without(after, added, removed, before)
        if not waiting.added and not waiting.removed:
            session.delete(waiting)


def _without(
    old: Iterable[UUID],
    cancelled: Collection[UUID],
    new: Iterable[UUID],
    known: Collection[UUID],
) -> list[UUID]:
    kept = {one for one in old if one not in cancelled}
    return sorted(kept | {one for one in new if one not in known})


def delete_expired(session: Session) -> int:
    """Deletes the events whose time is over, with everything that they hold."""
    gone = session.scalars(
        delete(Event).where(Event.expires_at <= func.now()).returning(Event.id)
    )
    return len(gone.all())
