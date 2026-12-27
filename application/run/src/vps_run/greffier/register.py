# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Compares what was just read with what the log says, and adds the differences to it.

An entry is a JSON object with sorted keys. The events of a tag are `first` (the first time that
its action is read), `new`, `moved`, `deleted` and `returned`. `follow` and `unfollow` say which
actions are read, and `round` closes each round: it holds the hash of all the tags, so the log
also proves what did not move.
"""

import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from itertools import batched
from typing import Any

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.orm import Session

from vps_bdd.log import complete, log_size, reader
from vps_bdd.merkle import leaf_hash, root
from vps_bdd.models.greffier import MOVEMENTS, Action, Entry, Head, Tag
from vps_run.greffier.git import Reading
from vps_run.greffier.kinds import kind_of
from vps_run.greffier.note import SigningKey

# Any number, always the same: two rounds are not written at the same time.
LOCK = 8_227_747
ROWS = 1000


class Refused(Exception):
    """Why a round is not written."""


@dataclass
class Known:
    """What the log says last of a tag."""

    commit: str | None
    kind: str
    first_seen_at: datetime
    position: int
    changed_at: datetime
    movements: int


def moment(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def digest(tags: Iterable[tuple[str, str, str]]) -> str:
    """The hash of the lines `action tag commit`, sorted by their bytes."""
    lines = sorted(
        f"{action} {tag} {commit}\n".encode() for action, tag, commit in tags
    )
    return sha256(b"".join(lines)).hexdigest()


def last_round(session: Session) -> datetime | None:
    return session.scalar(select(func.max(Entry.at)).where(Entry.event == "round"))


def check_key(session: Session, key: SigningKey) -> None:
    """The readers of a log trust one key: another one must not take its place unseen."""
    query = select(Head.key).where(~Head.temporary).order_by(Head.size.desc()).limit(1)
    signed_by = session.scalar(query)
    if signed_by and signed_by != key.verifier:
        raise Refused("the log is signed with another key than GREFFIER_SIGNING_KEY")


class Writer:
    """Adds the entries of one round, in the transaction of the session."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.start = log_size(session)
        self.rows: list[dict[str, Any]] = []

    @property
    def position(self) -> int:
        """Where the next entry goes."""
        return self.start + len(self.rows)

    def add(self, event: str, at: datetime, body: dict[str, Any], **row: Any) -> None:
        content = {"v": 1, "event": event, "at": moment(at), **body}
        line = json.dumps(content, sort_keys=True, separators=(",", ":"))
        columns = ("action_id", "tag", "before", "after", "previous_read_at")
        self.rows.append(
            {
                **dict.fromkeys(columns),
                "position": self.position,
                "body": line,
                "hash": leaf_hash(line.encode()),
                "event": event,
                "at": at,
                **row,
            }
        )

    def close(self, key: SigningKey, at: datetime) -> int:
        """Writes the entries and signs the head. Returns the size of the log."""
        for rows in batched(self.rows, ROWS, strict=False):
            self.session.execute(insert(Entry), list(rows))
        size = self.position
        complete(self.session, self.start, size)
        note = key.checkpoint(size, root(reader(self.session), 0, size))
        head = Head(size=size, at=at, note=note, key=key.verifier)
        head.temporary = key.temporary
        self.session.add(head)
        return size


def follow(writer: Writer, names: Sequence[str], at: datetime) -> dict[str, Action]:
    """Writes which actions were added to the list or removed from it."""
    session = writer.session
    actions = {action.name: action for action in session.scalars(select(Action))}
    for name in names:
        if name not in actions:
            actions[name] = Action(name=name, followed=False)
            session.add(actions[name])
    session.flush()
    for name, action in sorted(actions.items()):
        if action.followed != (name in names):
            action.followed = not action.followed
            event = "follow" if action.followed else "unfollow"
            writer.add(event, at, {"action": name}, action_id=action.id)
    return {name: actions[name] for name in names}


def compare(
    writer: Writer, action: Action, reading: Reading, known: dict[str, Known]
) -> set[str]:
    """Writes what changed in the tags of an action. Returns the names that changed."""
    changed = set()
    previous = action.last_read_at
    for tag in sorted(reading.tags.keys() | known.keys()):
        last = known.get(tag)
        before, after = last.commit if last else None, reading.tags.get(tag)
        if before == after:
            continue
        if last is None:
            event = "new" if previous else "first"
        elif after is None:
            event = "deleted"
        else:
            event = "moved" if before else "returned"
        known[tag] = Known(
            commit=after,
            kind=last.kind if last else "",
            first_seen_at=last.first_seen_at if last else reading.at,
            position=writer.position,
            changed_at=reading.at,
            movements=(last.movements if last else 0) + (event in MOVEMENTS),
        )
        change = {"tag": tag, "before": before, "after": after}
        writer.add(
            event,
            reading.at,
            {
                "action": action.name,
                "previous_read": moment(previous) if previous else None,
                **change,
            },
            action_id=action.id,
            previous_read_at=previous,
            **change,
        )
        changed.add(tag)
    # A new v1.2.1 tells that v1.2 is made to move.
    for tag, state in known.items():
        kind = kind_of(tag, known.keys())
        if kind != state.kind:
            state.kind = kind
            changed.add(tag)
    return changed


def save(session: Session, action: Action, known: dict[str, Known]) -> None:
    """Writes the last state of some tags."""
    rows = [{"action_id": action.id, "name": tag, **vars(known[tag])} for tag in known]
    for some in batched(rows, ROWS, strict=False):
        query = upsert(Tag).values(list(some))
        values = {name: query.excluded[name] for name in Known.__annotations__}
        key = ["action_id", "name"]
        session.execute(query.on_conflict_do_update(index_elements=key, set_=values))


def write_round(
    session: Session,
    readings: Sequence[Reading],
    started: datetime,
    ended: datetime,
    key: SigningKey,
) -> int:
    """Adds a round to the log, and returns its size."""
    session.execute(text(f"SELECT pg_advisory_xact_lock({LOCK})"))
    previous = last_round(session)
    if previous and previous >= started:
        raise Refused("another round was written meanwhile")
    check_key(session, key)

    writer = Writer(session)
    actions = follow(writer, [reading.action for reading in readings], started)
    state: list[tuple[str, str, str]] = []
    failed = []
    columns = [getattr(Tag, name) for name in Known.__annotations__]
    for reading in readings:
        action = actions[reading.action]
        query = select(Tag.name, *columns).where(Tag.action_id == action.id)
        known = {name: Known(*values) for name, *values in session.execute(query)}
        values: dict[str, Any] = {"failure": reading.failure}
        if reading.failure:
            failed.append(action.name)
        else:
            changed = compare(writer, action, reading, known)
            save(session, action, {tag: known[tag] for tag in changed})
            values["last_read_at"] = reading.at
        session.execute(update(Action).where(Action.id == action.id).values(values))
        for tag, last in known.items():
            if last.commit:
                state.append((action.name, tag, last.commit))

    body = {
        "started": moment(started),
        "read": len(readings) - len(failed),
        "failed": sorted(failed),
        "tags": len(state),
        "state": digest(state),
    }
    writer.add("round", ended, body)
    return writer.close(key, ended)
