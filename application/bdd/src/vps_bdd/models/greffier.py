# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The register of the tags of GitHub Actions.

`greffier_entry`, `greffier_node` and `greffier_head` are the log: triggers refuse to change
or to delete their rows. The two other tables are read from it, to answer faster.
"""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from vps_bdd.base import Base

# What happened to a tag, once it was read a first time.
MOVEMENTS = ("moved", "deleted", "returned")
IS_MOVEMENT = text("event IN ('moved', 'deleted', 'returned')")


class Action(Base):
    """A repository whose tags are read."""

    __tablename__ = "greffier_action"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(140), unique=True)
    followed: Mapped[bool]
    last_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Why the last round could not read it, empty when it did.
    failure: Mapped[str] = mapped_column(String(100), server_default="")


class Entry(Base):
    """An entry of the log. The tree is made of `body`; the columns repeat what it says."""

    __tablename__ = "greffier_entry"
    __table_args__ = (
        Index(None, "action_id", "tag", "position"),
        Index("ix_greffier_entry_movement", "position", postgresql_where=IS_MOVEMENT),
        Index(
            "ix_greffier_entry_round",
            "at",
            postgresql_where=text("event = 'round'"),
        ),
    )

    position: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=False
    )
    body: Mapped[str] = mapped_column(Text)
    hash: Mapped[bytes] = mapped_column(LargeBinary)
    # first, new, moved, deleted, returned; follow, unfollow; round.
    event: Mapped[str] = mapped_column(String(10))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    action_id: Mapped[int | None] = mapped_column(ForeignKey("greffier_action.id"))
    tag: Mapped[str | None] = mapped_column(String(250))
    before: Mapped[str | None] = mapped_column(String(64))
    after: Mapped[str | None] = mapped_column(String(64))
    previous_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Node(Base):
    """The hash of a full subtree of 256 ** level leaves, from level 1."""

    __tablename__ = "greffier_node"

    level: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    position: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=False
    )
    hash: Mapped[bytes] = mapped_column(LargeBinary)


class Head(Base):
    """A signed head of the log: what its first `size` entries are."""

    __tablename__ = "greffier_head"

    size: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The signed checkpoint, https://c2sp.org/tlog-checkpoint.
    note: Mapped[str] = mapped_column(Text)
    # The key that checks it, https://c2sp.org/signed-note.
    key: Mapped[str] = mapped_column(String(300))
    # Signed with a key made for the occasion, which proves nothing.
    temporary: Mapped[bool]


class Tag(Base):
    """What the log says last of a tag."""

    __tablename__ = "greffier_tag"

    action_id: Mapped[int] = mapped_column(
        ForeignKey("greffier_action.id"), primary_key=True
    )
    name: Mapped[str] = mapped_column(String(250), primary_key=True)
    # exact, floating or other: read in its name, so not in the log.
    kind: Mapped[str] = mapped_column(String(10))
    # Nothing once deleted.
    commit: Mapped[str | None] = mapped_column(String(64))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Its last entry in the log.
    position: Mapped[int] = mapped_column(BigInteger)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    movements: Mapped[int] = mapped_column(server_default="0")
