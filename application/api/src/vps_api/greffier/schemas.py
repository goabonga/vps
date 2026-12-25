# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the register answers."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

Kind = Literal["exact", "floating", "other"]


class Log(BaseModel):
    """The last signed head."""

    name: str
    size: int
    at: datetime
    key: str
    temporary: bool


class Round(BaseModel):
    position: int
    started: datetime
    ended: datetime
    read: int
    failed: list[str]
    tags: int


class Movements(BaseModel):
    """How many times the tags of each kind moved, were deleted or came back."""

    exact: int
    floating: int
    other: int


class Summary(BaseModel):
    """`log` and `last_round` are missing until the first round."""

    log: Log | None
    last_round: Round | None
    first_round_at: datetime | None
    actions: int
    tags: int
    movements: Movements


class ActionLine(BaseModel):
    name: str
    followed: bool
    last_read_at: datetime | None
    failure: str
    tags: int
    exact_movements: int
    floating_movements: int
    last_movement_at: datetime | None


class ActionDetail(ActionLine):
    first_read_at: datetime | None


class TagState(BaseModel):
    """`commit` is missing once the tag is deleted."""

    name: str
    kind: Kind
    commit: str | None
    first_seen_at: datetime
    changed_at: datetime
    position: int
    movements: int


class TagPage(BaseModel):
    total: int
    tags: list[TagState]


class Event(BaseModel):
    """What happened to a tag, between `previous_read_at` and `at`."""

    position: int
    event: Literal["first", "new", "moved", "deleted", "returned"]
    action: str
    tag: str
    kind: Kind
    before: str | None
    after: str | None
    at: datetime
    previous_read_at: datetime | None


class Lookup(BaseModel):
    """What a workflow uses: `tag` when it names one, `commit_tags` when it is a commit."""

    action: str
    reference: str
    last_read_at: datetime | None
    failure: str
    tag: TagState | None
    # When there is no such tag, the same one with or without its v.
    similar: str | None
    # The exact versions on the same commit as the tag, or on the commit itself.
    versions: list[str]
    # Every tag of the register that pointed to this commit once.
    commit_tags: list[str]
    events: list[Event]


class PastCommit(BaseModel):
    """`certain`: read before and after this date without a change. `between`: it changed
    between two readings around this date. `unread`: not read again since this date."""

    action: str
    tag: str
    date: datetime
    status: Literal["certain", "between", "unread"]
    commit: str | None
    event: Event
    next_event: Event | None
    last_read_at: datetime | None


class LogEntry(BaseModel):
    """An entry as the tree holds it, and the head that proves it."""

    position: int
    body: str
    proof: str
