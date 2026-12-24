# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The lines of the log: works, contracts, checks and events, and what they make due."""

from collections.abc import Iterable
from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import AfterValidator, Field, TypeAdapter, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vps_api.building_log import access, rules
from vps_api.building_log.access import Reading, Writing
from vps_api.building_log.limits import problem
from vps_api.building_log.texts import Body, Day, Long, Name, Short
from vps_api.database import DatabaseSession
from vps_bdd.models.building_log import Building, Entry

router = APIRouter()

MAX_ENTRIES = 500

# "building" is about all of it, such as an insurance.
Part = Literal[
    "building",
    "roof",
    "facade",
    "structure",
    "stairs",
    "lift",
    "pipes",
    "electricity",
    "heating",
    "doors",
    "cellar",
    "outside",
]
Guarantee = Literal["completion", "equipment", "ten_year"]


def _sorted[Item: (date, str)](values: list[Item]) -> list[Item]:
    return sorted(set(values))


class _Line(Body):
    part: Part
    title: Name
    company: Short = ""
    # Where the paper is, such as "red folder, second box".
    paper: Short = ""
    note: Long = ""


class Work(_Line):
    kind: Literal["work"]
    received_on: Day
    guarantees: Annotated[
        list[Guarantee], Field(max_length=3), AfterValidator(_sorted)
    ] = []
    # The reference of the insurance that pays before anybody is found responsible.
    damage_insurance: Short = ""


class Contract(_Line):
    kind: Literal["contract"]
    reference: Short = ""
    starts_on: Day
    ends_on: Day | None = None
    # In months: how long it renews itself for, 0 when it does not, and the notice to leave it.
    renewal: Annotated[int, Field(strict=True, ge=0, le=120)] = 0
    notice: Annotated[int, Field(strict=True, ge=0, le=24)] = 0

    @model_validator(mode="after")
    def in_order(self) -> "Contract":
        if self.ends_on and self.ends_on < self.starts_on:
            raise ValueError("a contract ends after its start")
        if not self.ends_on and (self.renewal or self.notice):
            raise ValueError("a renewal and a notice need an end")
        return self


class Check(_Line):
    kind: Literal["check"]
    # In months.
    every: Annotated[int, Field(strict=True, ge=1, le=240)]
    done_on: Annotated[list[Day], Field(max_length=100), AfterValidator(_sorted)] = []


class Event(_Line):
    kind: Literal["event"]
    happened_on: Day


EntryBody = Annotated[Work | Contract | Check | Event, Field(discriminator="kind")]
LINE: TypeAdapter[Work | Contract | Check | Event] = TypeAdapter(EntryBody)

Line = Work | Contract | Check | Event


def line_of(entry: Entry) -> Line:
    return LINE.validate_python({**entry.details, "kind": entry.kind})


def new_entry(building: Building, line: Line) -> Entry:
    return Entry(
        building_id=building.id,
        kind=line.kind,
        details=line.model_dump(mode="json", exclude={"kind"}),
    )


def entries_of(session: Session, building: UUID) -> list[tuple[str, Line]]:
    rows = session.scalars(select(Entry).where(Entry.building_id == building))
    return [(str(row.id), line_of(row)) for row in rows]


def _due(identifier: str, line: Line, on: date) -> Iterable[dict[str, Any]]:
    """The dates of a line that somebody must not miss."""

    def item(what: str, day: date | None) -> dict[str, Any]:
        return {
            "entry": identifier,
            "what": what,
            "on": day,
            "days": (day - on).days if day else None,
        }

    match line:
        case Work():
            for guarantee in line.guarantees:
                if rules.guarantee_runs(line.received_on, guarantee, on):
                    end = rules.guarantee_end(line.received_on, guarantee)
                    yield item(guarantee, end)
        case Contract():
            term = rules.term(
                line.starts_on, line.ends_on, line.renewal, line.notice, on
            )
            if term.leave_by and term.leave_by >= on:
                yield item("leave_by", term.leave_by)
            elif term.leave_by:
                yield item("renews", term.ends_on)
            elif term.ends_on:
                yield item("contract_end", term.ends_on)
        case Check():
            yield item("check", rules.next_check(line.done_on, line.every))


def _dates(line: Line, on: date) -> dict[str, Any]:
    """What the page would otherwise have to compute."""
    match line:
        case Work():
            return {
                "guarantees_until": [
                    {
                        "guarantee": one,
                        "until": rules.guarantee_end(line.received_on, one),
                        "runs": rules.guarantee_runs(line.received_on, one, on),
                    }
                    for one in line.guarantees
                ]
            }
        case Contract():
            term = rules.term(
                line.starts_on, line.ends_on, line.renewal, line.notice, on
            )
            return {
                "term": {
                    "ends_on": term.ends_on,
                    "leave_by": term.leave_by,
                    "runs": term.runs,
                }
            }
        case Check():
            return {"next_on": rules.next_check(line.done_on, line.every)}
        case Event():
            return {}


def coverage(
    entries: Iterable[tuple[str, Line]], part: str, on: date
) -> dict[str, list[dict[str, Any]]]:
    """What still ran on a day for a part of the building: where to ask before paying."""
    works, contracts = [], []
    for identifier, line in entries:
        if line.part not in (part, "building"):
            continue
        about = {
            "entry": identifier,
            **line.model_dump(include={"title", "company", "paper"}),
        }
        dates = _dates(line, on)
        if isinstance(line, Work):
            running = [one for one in dates["guarantees_until"] if one["runs"]]
            if running:
                insurance = line.damage_insurance
                works.append(
                    {**about, "guarantees": running, "damage_insurance": insurance}
                )
        elif isinstance(line, Contract) and dates["term"]["runs"]:
            contracts.append({**about, "reference": line.reference})
    return {"works": works, "contracts": contracts}


@router.get("/entries")
def read_entries(opened: Reading, session: DatabaseSession) -> dict[str, Any]:
    """The whole log, and what is due, the first one first. Never done comes before all."""
    on = access.today()
    entries = entries_of(session, opened.building.id)
    due = [item for identifier, line in entries for item in _due(identifier, line, on)]
    return {
        "today": on,
        "entries": [
            {"id": identifier, **line.model_dump(), **_dates(line, on)}
            for identifier, line in entries
        ],
        "due": sorted(due, key=lambda item: (item["on"] or date.min, item["entry"])),
    }


@router.get("/coverage")
def read_coverage(
    opened: Reading, session: DatabaseSession, part: Part, on: Annotated[Day, Query()]
) -> dict[str, list[dict[str, Any]]]:
    return coverage(entries_of(session, opened.building.id), part, on)


@router.post("/entries", status_code=201)
def add_entry(
    body: EntryBody, building: Writing, session: DatabaseSession
) -> dict[str, UUID]:
    count = session.scalar(
        select(func.count(Entry.id)).where(Entry.building_id == building.id)
    )
    if (count or 0) >= MAX_ENTRIES:
        raise problem(409, "full", f"a building holds {MAX_ENTRIES} lines")
    entry = new_entry(building, body)
    session.add(entry)
    session.commit()
    return {"id": entry.id}


def _entry(session: Session, building: Building, identifier: UUID) -> Entry:
    entry = session.scalar(
        select(Entry).where(Entry.id == identifier, Entry.building_id == building.id)
    )
    if entry is None:
        raise problem(404, "not_found", "this line does not exist")
    return entry


@router.put("/entries/{identifier}", status_code=204)
def change_entry(
    identifier: UUID, body: EntryBody, building: Writing, session: DatabaseSession
) -> None:
    entry = _entry(session, building, identifier)
    changed = new_entry(building, body)
    entry.kind, entry.details = changed.kind, changed.details
    session.commit()


@router.delete("/entries/{identifier}", status_code=204)
def delete_entry(identifier: UUID, building: Writing, session: DatabaseSession) -> None:
    session.delete(_entry(session, building, identifier))
    session.commit()
