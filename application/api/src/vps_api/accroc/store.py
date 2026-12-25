# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What is kept, for how long, and how much."""

import json
import zlib
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, undefer

from vps_api.accroc import report, words
from vps_api.accroc.compare import Use
from vps_api.accroc.limits import problem
from vps_api.accroc.schema import READ, SENT, Document
from vps_bdd.models import accroc as tables

REFERENCE = "reference"
CANDIDATE = "candidate"

KEPT = timedelta(days=180)
DEMO_KEPT = timedelta(days=1)

MAX_SPACES = 3000
MAX_APIS = 12
MAX_USES = 200
MAX_FIELDS = 400
MAX_REPORTS = 10
# Of compressed descriptions, for everybody.
MAX_STORED = 2 * 2**30

FULL = "The service is full for now."


def now() -> datetime:
    return datetime.now(UTC)


def purge(session: Session) -> None:
    """Deletes the spaces that nobody used for too long."""
    session.execute(delete(tables.Space).where(tables.Space.expires_at < now()))


def new_space(session: Session, name: str, secret: bytes, demo: bool) -> tables.Space:
    purge(session)
    if (session.scalar(select(func.count(tables.Space.id))) or 0) >= MAX_SPACES:
        raise problem(503, "full", FULL)
    kept = DEMO_KEPT if demo else KEPT
    space = tables.Space(
        name=name, secret_hash=secret, demo=demo, expires_at=now() + kept
    )
    session.add(space)
    session.flush()
    return space


def open_space(session: Session, secret: bytes) -> tables.Space | None:
    space = session.scalar(
        select(tables.Space).where(
            tables.Space.secret_hash == secret, tables.Space.expires_at > now()
        )
    )
    if space:
        _keep(space)
    return space


def _keep(space: tables.Space) -> None:
    """A space in use lives longer. Written once a day at most; an example ends."""
    if not space.demo and space.expires_at < now() + KEPT - timedelta(days=1):
        space.expires_at = now() + KEPT


def open_push(session: Session, secret: bytes) -> tables.Api | None:
    """The API whose pipeline has this secret."""
    api = session.scalar(select(tables.Api).where(tables.Api.push_hash == secret))
    space = session.get(tables.Space, api.space_id) if api else None
    if api is None or space is None or space.expires_at <= now():
        return None
    _keep(space)
    return api


def add_api(session: Session, space_id: UUID, name: str) -> tables.Api:
    # One at a time in a space, so that two requests cannot go over the limit.
    session.execute(
        select(tables.Space.id).where(tables.Space.id == space_id).with_for_update()
    )
    count = select(func.count(tables.Api.id)).where(tables.Api.space_id == space_id)
    if (session.scalar(count) or 0) >= MAX_APIS:
        raise problem(409, "too_many", f"A space follows at most {MAX_APIS} APIs.")
    api = tables.Api(space_id=space_id, name=name)
    session.add(api)
    session.flush()
    return api


# Descriptions.


def put_description(
    session: Session, api_id: UUID, role: str, document: Document
) -> tables.Description:
    """Replaces the description that had this role. A new reference has no candidate yet."""
    tree = document.tree
    text = json.dumps(tree, separators=(",", ":"), ensure_ascii=False)
    content = zlib.compress(text.encode(), 6)
    stored = session.scalar(select(func.sum(tables.Description.size))) or 0
    if stored + len(content) > MAX_STORED:
        raise problem(503, "full", FULL)
    lock_api(session, api_id)
    gone = [role] if role == CANDIDATE else [REFERENCE, CANDIDATE]
    session.execute(
        delete(tables.Description).where(
            tables.Description.api_id == api_id, tables.Description.role.in_(gone)
        )
    )
    info = tree["info"]
    description = tables.Description(
        api_id=api_id,
        role=role,
        title=info["title"],
        version=info["version"],
        digest=report.digest(tree),
        operations=len(document.operations),
        size=len(content),
        content=content,
    )
    session.add(description)
    session.flush()
    return description


def lock_api(session: Session, api_id: UUID) -> None:
    """What follows is alone to change this API, which may be gone meanwhile."""
    found = session.scalar(
        select(tables.Api.id).where(tables.Api.id == api_id).with_for_update()
    )
    if found is None:
        raise not_found()


def not_found() -> Exception:
    return problem(404, "not_found", "This API is not in your space, or no longer.")


def find_description(
    session: Session, api_id: UUID, role: str
) -> tables.Description | None:
    return session.scalar(
        select(tables.Description).where(
            tables.Description.api_id == api_id, tables.Description.role == role
        )
    )


def load(session: Session, api_id: UUID, role: str) -> Document:
    content = session.scalar(
        select(tables.Description.content).where(
            tables.Description.api_id == api_id, tables.Description.role == role
        )
    )
    if content is None:
        raise problem(409, "no_description", "Add the reference description first.")
    return Document(json.loads(zlib.decompress(content)))


# Uses.


def uses_of(session: Session, api_id: UUID) -> list[Use]:
    rows = session.scalars(
        select(tables.Use)
        .where(tables.Use.api_id == api_id)
        .order_by(tables.Use.position)
    )
    return [
        Use(
            row.method,
            row.path,
            frozenset(row.sends),
            frozenset(row.reads),
            tuple((name, tuple(given)) for name, given in row.sent_values.items()),
        )
        for row in rows
    ]


def fitted(document: Document, uses: list[Use]) -> tuple[list[Use], list[str]]:
    """The uses that the description knows, and the names of the others."""
    kept: list[Use] = []
    lost: list[str] = []
    seen: set[tuple[str, str]] = set()
    for use in uses:
        operation = document.find(use.method, use.path)
        if operation is None:
            lost.append(f"{use.method.upper()} {use.path}")
            continue
        if operation.key in seen:
            continue
        seen.add(operation.key)
        known: dict[str, frozenset[str]] = {}
        for direction, roots in (
            (SENT, document.sent(operation)),
            (READ, document.read(operation)),
        ):
            found = {
                address
                for address in use.of(direction)
                if document.at(roots, address, direction) is not False
            }
            known[direction] = frozenset(found)
            lost += [
                f"{operation.name} {words.field(address)}"
                for address in sorted(use.of(direction) - found)
            ]
        sent = document.sent(operation)
        values = []
        for address, given in use.values:
            if address not in known[SENT]:
                continue
            listed = document.view(document.at(sent, address, SENT)).enum or ()
            names = {repr(one) for one in listed}
            kept_values = tuple(one for one in given if repr(one) in names)
            if kept_values:
                values.append((address, kept_values))
        kept.append(
            Use(
                operation.method,
                operation.path,
                known[SENT],
                known[READ],
                tuple(values),
            )
        )
    return kept, lost


def put_uses(session: Session, api_id: UUID, uses: list[Use]) -> None:
    lock_api(session, api_id)
    session.execute(delete(tables.Use).where(tables.Use.api_id == api_id))
    session.add_all(
        tables.Use(
            api_id=api_id,
            position=position,
            method=use.method,
            path=use.path,
            sends=sorted(use.sends),
            reads=sorted(use.reads),
            sent_values={address: list(given) for address, given in use.values},
        )
        for position, use in enumerate(uses)
    )
    session.flush()


# Reports.


def add_report(
    session: Session, api_id: UUID, content: dict[str, Any], instead: bool = False
) -> tables.Report:
    """Keeps a report. instead: of the last one, when only the uses changed."""
    lock_api(session, api_id)
    of_api = (
        select(tables.Report.id)
        .where(tables.Report.api_id == api_id)
        .order_by(tables.Report.id.desc())
    )
    old = list(session.scalars(of_api))
    gone = old[:1] if instead else old[MAX_REPORTS - 1 :]
    session.execute(delete(tables.Report).where(tables.Report.id.in_(gone)))
    row = tables.Report(
        api_id=api_id,
        verdict=content["verdict"],
        breaks=content["counts"]["breaks"],
        checks=content["counts"]["check"],
        old_version=content["old"]["version"],
        new_version=content["new"]["version"],
        content=content,
    )
    session.add(row)
    session.flush()
    return row


def reports_of(session: Session, api_id: UUID) -> list[tables.Report]:
    return list(
        session.scalars(
            select(tables.Report)
            .where(tables.Report.api_id == api_id)
            .order_by(tables.Report.id.desc())
        )
    )


def find_report(session: Session, api_id: UUID, number: int) -> tables.Report | None:
    return session.scalar(
        select(tables.Report)
        .where(tables.Report.api_id == api_id, tables.Report.id == number)
        .options(undefer(tables.Report.content))
    )
