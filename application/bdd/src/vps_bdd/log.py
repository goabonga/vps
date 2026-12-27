# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The log of the register: its tree, read and extended in PostgreSQL."""

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from vps_bdd.merkle import WIDTH, Read, fold
from vps_bdd.models.greffier import Entry, Node


def reader(session: Session) -> Read:
    """Reads the hashes that the database stores."""

    def read(level: int, start: int, end: int) -> list[bytes]:
        query = (
            select(Entry.hash).order_by(Entry.position)
            if level == 0
            else select(Node.hash).where(Node.level == level).order_by(Node.position)
        )
        position = Entry.position if level == 0 else Node.position
        found = list(
            session.scalars(query.where(position >= start, position < end)).all()
        )
        if len(found) != end - start:
            raise ValueError(f"no hashes {start} to {end} at level {level}")
        return found

    return read


def log_size(session: Session) -> int:
    last = session.scalar(select(func.max(Entry.position)))
    return 0 if last is None else last + 1


def complete(session: Session, before: int, after: int) -> None:
    """Stores the subtrees that the entries from `before` to `after` made full."""
    read = reader(session)
    level = 0
    while (after := after // WIDTH) > (before := before // WIDTH):
        hashes = [
            fold(read(level, position * WIDTH, (position + 1) * WIDTH))
            for position in range(before, after)
        ]
        level += 1
        session.execute(
            insert(Node),
            [
                {"level": level, "position": position, "hash": hash_}
                for position, hash_ in enumerate(hashes, before)
            ],
        )
