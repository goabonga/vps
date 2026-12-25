# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The log, for the ones who check it: https://c2sp.org/tlog-tiles.

Its prefix is /api/greffier/log. A program that reads such logs needs nothing else.
"""

import re
from base64 import b64encode
from struct import pack

from sqlalchemy import select
from sqlalchemy.orm import Session

from vps_api.greffier.queries import last_head
from vps_api.greffier.schemas import LogEntry
from vps_bdd.log import reader
from vps_bdd.merkle import WIDTH, inclusion
from vps_bdd.models.greffier import Entry

PATH = re.compile(r"((?:x\d{3}/)*\d{3})(?:\.p/([1-9]\d{0,2}))?")
# Enough for 256 ** 4 entries. It keeps the numbers small for PostgreSQL.
MAX_DIGITS = 12


def tile_span(path: str) -> tuple[int, int] | None:
    """The first hash of a tile and how many it holds: x001/x234/067, or 067.p/12."""
    match = PATH.fullmatch(path)
    if not match:
        return None
    digits = match[1].replace("x", "").replace("/", "")
    width = int(match[2] or WIDTH)
    # One way only to write each number.
    if len(digits) > MAX_DIGITS or (len(digits) > 3 and digits.startswith("000")):
        return None
    if match[2] and width >= WIDTH:
        return None
    return int(digits) * WIDTH, width


def tile(session: Session, level: int, path: str) -> bytes | None:
    """The hashes of a tile, nothing when the log is not that long."""
    span = tile_span(path)
    if span is None:
        return None
    start, width = span
    try:
        return b"".join(reader(session)(level, start, start + width))
    except ValueError:
        return None


def entry_bundle(session: Session, path: str) -> bytes | None:
    """The entries of a tile of level 0, each one after its length."""
    span = tile_span(path)
    if span is None:
        return None
    start, width = span
    query = (
        select(Entry.body)
        .where(Entry.position >= start, Entry.position < start + width)
        .order_by(Entry.position)
    )
    bodies = [body.encode() for body in session.scalars(query)]
    if len(bodies) != width:
        return None
    return b"".join(pack(">H", len(body)) + body for body in bodies)


def log_entry(session: Session, position: int) -> LogEntry | None:
    """An entry and its proof, https://c2sp.org/tlog-proof, against the last head."""
    head = last_head(session)
    if head is None or position >= head.size:
        return None
    body = session.scalars(select(Entry.body).where(Entry.position == position)).one()
    path = inclusion(reader(session), position, head.size)
    lines = ["c2sp.org/tlog-proof@v1", f"index {position}"]
    lines += [b64encode(hash_).decode() for hash_ in path]
    proof = "\n".join(lines) + f"\n\n{head.note}"
    return LogEntry(position=position, body=body, proof=proof)
