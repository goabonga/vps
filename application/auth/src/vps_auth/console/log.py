# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The pages of the audit log: who did what, to whom, and when. They only read."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy.orm import Session

from vps_auth import accounts, journal
from vps_auth.console.access import Con, Console
from vps_auth.journal import KINDS, Filter
from vps_auth.service import Refusal

router = APIRouter()
# What the form remembers from one page to the next one.
FIELDS = ("what", "actor", "person", "client", "kind", "since", "until")


def account_of(db: Session, typed: str) -> UUID | None:
    """An address, or the number of an account that may be gone."""
    if not typed:
        return None
    try:
        return UUID(typed)
    except ValueError:
        return accounts.find(db, typed).id


def day(typed: str) -> datetime | None:
    if not typed:
        return None
    try:
        return datetime.combine(date.fromisoformat(typed), datetime.min.time(), UTC)
    except ValueError as error:
        raise Refusal("a date is written like 2026-12-24") from error


def read_filter(db: Session, given: dict[str, str]) -> Filter:
    kind = given.get("kind", "")
    if kind and kind not in KINDS:
        raise Refusal("there is no such kind of line")
    until = day(given.get("until", ""))
    try:
        last = until + timedelta(days=1) if until else None
    except OverflowError as error:
        raise Refusal("a date is written like 2026-12-24") from error
    return Filter(
        everything=given.get("what") == "everything",
        commands=given.get("what") == "commands",
        actor=account_of(db, given.get("actor", "")),
        person=account_of(db, given.get("person", "")),
        client=given.get("client", ""),
        kind=kind,
        since=day(given.get("since", "")),
        until=last,
    )


def show(console: Console, given: dict[str, str], before: int | None) -> Response:
    lines: list[journal.Line] = []
    error, more = "", False
    with console.reading() as db:
        try:
            lines, more = journal.read(db, read_filter(db, given), before)
        except Refusal as refusal:
            error = str(refusal)
    return console.page(
        "log.html",
        400 if error else 200,
        lines=lines,
        more=more,
        error=error,
        given={name: given.get(name, "") for name in FIELDS},
        kinds=KINDS,
        first=before is None,
    )


def asked(console: Console) -> dict[str, str]:
    return {
        name: value.strip() for name, value in console.form.items() if name in FIELDS
    }


@router.get("/log")
def show_first(console: Con) -> Response:
    return show(console, {}, None)


@router.post("/log")
def search(console: Con) -> Response:
    """It changes nothing. A form, so that no address is in the log of a proxy."""
    before = console.form.get("before", "")
    if before and not (before.isascii() and before.isdigit() and len(before) < 19):
        raise HTTPException(400, "There is no such page.")
    return show(console, asked(console), int(before) if before else None)


@router.post("/log/export")
def export(console: Con) -> Response:
    """The same lines, in a file. The export is a line of the log too."""
    with console.changing() as (service, db):
        wanted = read_filter(db, asked(console))
        lines, more = journal.read(db, wanted, most=journal.MOST)
        told = f"{len(lines)} lines{', and there are older ones' if more else ''}"
        service.record(db, "log-exported", wanted.person, detail=told)
        console.tell(db, f"The audit log was exported: {told}.")
        content = journal.as_csv(lines)
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="accounts-log.csv"',
            "Cache-Control": "no-store",
        },
    )
