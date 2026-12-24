# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The questions to the register, in SQL."""

import json
import re
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import Row, Select, and_, func, select
from sqlalchemy.orm import Session

from vps_api.greffier.schemas import (
    ActionDetail,
    ActionLine,
    Event,
    Kind,
    Log,
    Lookup,
    Movements,
    PastCommit,
    Round,
    Summary,
    TagPage,
    TagState,
)
from vps_bdd.models.greffier import MOVEMENTS, Action, Entry, Head, Tag

COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
# How many events and names an answer holds at most.
MANY = 50


def last_head(session: Session) -> Head | None:
    return session.scalar(select(Head).order_by(Head.size.desc()).limit(1))


def rounds(session: Session, limit: int) -> list[Round]:
    query = select(Entry.position, Entry.body).where(Entry.event == "round")
    rows = session.execute(query.order_by(Entry.at.desc()).limit(limit))
    return [
        Round(position=position, ended=body["at"], **body)
        for position, body in ((row[0], json.loads(row[1])) for row in rows)
    ]


def summary(session: Session) -> Summary:
    head = last_head(session)
    last = rounds(session, 1)
    first = session.scalar(select(func.min(Entry.at)).where(Entry.event == "round"))
    moved = {"exact": 0, "floating": 0, "other": 0}
    tags = 0
    query = select(Tag.kind, func.sum(Tag.movements), func.count(Tag.commit)).group_by(
        Tag.kind
    )
    for kind, movements, count in session.execute(query):
        moved[kind] = movements
        tags += count
    followed = select(func.count()).select_from(Action).where(Action.followed)
    log = None
    if head:
        names = ("size", "at", "key", "temporary")
        values = {name: getattr(head, name) for name in names}
        log = Log(name=head.note.partition("\n")[0], **values)
    return Summary(
        log=log,
        last_round=last[0] if last else None,
        first_round_at=first,
        actions=session.scalar(followed) or 0,
        tags=tags,
        movements=Movements(**moved),
    )


def action_lines() -> Select[*tuple[Any, ...]]:
    def moved(kind: str) -> Any:
        total = func.sum(Tag.movements).filter(Tag.kind == kind)
        return func.coalesce(total, 0).label(f"{kind}_movements")

    last = func.max(Tag.changed_at).filter(Tag.movements > 0)
    return (
        select(
            Action.name,
            Action.followed,
            Action.last_read_at,
            Action.failure,
            func.count(Tag.commit).label("tags"),
            moved("exact"),
            moved("floating"),
            last.label("last_movement_at"),
        )
        .outerjoin(Tag, Tag.action_id == Action.id)
        .group_by(Action.id)
        .order_by(func.lower(Action.name))
    )


def actions(session: Session) -> list[ActionLine]:
    rows = session.execute(action_lines()).mappings()
    return [ActionLine(**row) for row in rows]


def find_action(session: Session, name: str) -> Action | None:
    """GitHub does not tell the capitals of a name from its small letters."""
    query = select(Action).where(func.lower(Action.name) == name.lower())
    return session.scalar(query)


def action_detail(session: Session, action: Action) -> ActionDetail:
    line = session.execute(action_lines().where(Action.id == action.id)).mappings()
    first = select(func.min(Entry.at)).where(
        Entry.action_id == action.id, Entry.event == "first"
    )
    return ActionDetail(**line.one(), first_read_at=session.scalar(first))


def newest_first(name: str) -> list[tuple[int, str]]:
    """Sorts v10 after v9: the numbers of a name are compared as numbers."""
    parts = re.split(r"(\d+)", name)
    return [(int(part), "") if part.isdigit() else (-1, part) for part in parts]


def state(tag: Tag) -> TagState:
    return TagState.model_validate(tag, from_attributes=True)


def tags(
    session: Session,
    action: Action,
    text: str,
    kind: Kind | None,
    start: int,
    count: int,
) -> TagPage:
    """The tags that hold a text, the newest versions first."""
    query = select(Tag.name).where(Tag.action_id == action.id)
    if text:
        query = query.where(Tag.name.icontains(text, autoescape=True))
    if kind:
        query = query.where(Tag.kind == kind)
    names = sorted(session.scalars(query), key=newest_first, reverse=True)
    page = names[start : start + count]
    rows = session.scalars(
        select(Tag).where(Tag.action_id == action.id, Tag.name.in_(page))
    )
    found = {tag.name: state(tag) for tag in rows}
    return TagPage(total=len(names), tags=[found[name] for name in page])


def event_rows() -> Select[*tuple[Any, ...]]:
    return (
        select(Entry, Action.name, Tag.kind)
        .join(Action, Action.id == Entry.action_id)
        .join(Tag, and_(Tag.action_id == Entry.action_id, Tag.name == Entry.tag))
        .order_by(Entry.position.desc())
    )


def to_event(row: Row[*tuple[Any, ...]]) -> Event:
    entry, action, kind = row
    names = ("position", "event", "tag", "before", "after", "at", "previous_read_at")
    return Event(
        action=action, kind=kind, **{name: getattr(entry, name) for name in names}
    )


def movements(
    session: Session,
    kind: Kind | None = None,
    action: Action | None = None,
    before: int | None = None,
    count: int = MANY,
) -> list[Event]:
    """The last tags that moved, were deleted or came back."""
    query = event_rows().where(Entry.event.in_(MOVEMENTS)).limit(count)
    if kind:
        query = query.where(Tag.kind == kind)
    if action:
        query = query.where(Entry.action_id == action.id)
    if before is not None:
        query = query.where(Entry.position < before)
    return [to_event(row) for row in session.execute(query)]


def history(session: Session, action: Action, tag: str) -> list[Event]:
    """Every entry of a tag, the last one first."""
    query = event_rows().where(Entry.action_id == action.id, Entry.tag == tag)
    return [to_event(row) for row in session.execute(query.limit(MANY))]


def look_up(session: Session, action: Action, reference: str) -> Lookup:
    """What is known of the reference that a workflow uses: a tag, or a commit."""
    tag = session.get(Tag, (action.id, reference))
    commit = tag.commit if tag else None
    commit_tags: Sequence[str] = []
    if not tag and COMMIT.fullmatch(reference.lower()):
        commit = reference.lower()
        query = select(Entry.tag).where(
            Entry.action_id == action.id, Entry.after == commit
        )
        found = {name for name in session.scalars(query) if name}
        commit_tags = sorted(found, key=newest_first, reverse=True)[:MANY]
    similar = None
    if not tag:
        other = reference[1:] if reference.startswith("v") else f"v{reference}"
        close = session.get(Tag, (action.id, other))
        similar = close.name if close and close.commit else None
    versions: list[str] = []
    if commit:
        same = select(Tag.name).where(
            Tag.action_id == action.id, Tag.commit == commit, Tag.kind == "exact"
        )
        versions = sorted(session.scalars(same), key=newest_first, reverse=True)[:MANY]
    return Lookup(
        action=action.name,
        reference=reference,
        last_read_at=action.last_read_at,
        failure=action.failure,
        tag=state(tag) if tag else None,
        similar=similar,
        versions=versions,
        commit_tags=list(commit_tags),
        events=history(session, action, reference) if tag else [],
    )


def past_commit(
    session: Session, action: Action, tag: str, date: datetime
) -> PastCommit | None:
    """What a tag pointed to at a date, nothing when it was not read yet."""
    query = event_rows().where(Entry.action_id == action.id, Entry.tag == tag)
    last = session.execute(query.where(Entry.at <= date).limit(1)).one_or_none()
    if last is None:
        return None
    after = query.where(Entry.at > date).order_by(None).order_by(Entry.position)
    following = session.execute(after.limit(1)).one_or_none()
    event = to_event(last)
    next_event = to_event(following) if following else None
    read = next_event.previous_read_at if next_event else action.last_read_at
    status: Literal["certain", "between", "unread"] = "certain"
    if read is None or read < date:
        status = "between" if next_event else "unread"
    return PastCommit(
        action=action.name,
        tag=tag,
        date=date,
        status=status,
        commit=event.after,
        event=event,
        next_event=next_event,
        last_read_at=action.last_read_at,
    )
