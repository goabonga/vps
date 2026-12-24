# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The expenses and the refunds, shared between the lots to the exact cent."""

from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Path
from pydantic import AfterValidator, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, undefer

from vps_api.building_log.access import Reading, Writing
from vps_api.building_log.entries import Part, coverage, entries_of
from vps_api.building_log.limits import problem
from vps_api.building_log.split import split
from vps_api.building_log.texts import Body, Day, Identifier, Name, Short
from vps_api.database import DatabaseSession
from vps_bdd.models.building_log import Building, Expense

router = APIRouter()

MAX_EXPENSES = 500
# Ten million euros.
MAX_CENTS = 1_000_000_000


def _not_zero(cents: int) -> int:
    if cents == 0:
        raise ValueError("an amount is needed")
    return cents


Cents = Annotated[
    int,
    Field(strict=True, ge=-MAX_CENTS, le=MAX_CENTS),
    AfterValidator(_not_zero),
]


class Details(Body):
    """What an expense says beside its shares. A refund has a negative amount."""

    spent_on: Day
    label: Name
    company: Short = ""
    paper: Short = ""
    part: Part
    cents: Cents


class ExpenseBody(Details):
    key: Identifier


def shared(cents: int, lots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The lots with what each one owes: [{"lot", "name", "share", "cents"}]."""
    parts = split(cents, [lot["share"] for lot in lots])
    return [{**lot, "cents": part.cents} for lot, part in zip(lots, parts, strict=True)]


def new_expense(building: Building, body: ExpenseBody) -> Expense:
    key = next((key for key in building.keys if key["id"] == body.key), None)
    if key is None:
        raise problem(404, "unknown_key", "this key does not exist any more")
    if sum(key["shares"]) != key["total"]:
        raise problem(409, "wrong_total", "the shares do not add up to their total")
    lots = [
        {"lot": lot["id"], "name": lot["name"], "share": share}
        for lot, share in zip(building.lots, key["shares"], strict=True)
    ]
    return Expense(
        building_id=building.id,
        key_name=key["name"],
        parts=shared(body.cents, lots),
        **body.model_dump(exclude={"key"}),
    )


def summary(expense: Expense) -> dict[str, Any]:
    return {
        "spent_on": expense.spent_on,
        "label": expense.label,
        "company": expense.company,
        "paper": expense.paper,
        "part": expense.part,
        "cents": expense.cents,
        "key_name": expense.key_name,
    }


def explained(expense: Expense) -> dict[str, Any]:
    """The expense with each step of the rule, for who wants to do it again by hand."""
    steps = split(expense.cents, [part["share"] for part in expense.parts])
    return {
        **summary(expense),
        "total": sum(step.share for step in steps),
        # How many cents were left after the first step.
        "left": sum(step.extra for step in steps),
        "parts": [
            {**part, "remainder": step.remainder, "extra": step.extra}
            for part, step in zip(expense.parts, steps, strict=True)
        ],
    }


@router.get("/expenses")
def read_expenses(opened: Reading, session: DatabaseSession) -> list[dict[str, Any]]:
    """The last one first, without the part of each lot."""
    rows = session.scalars(
        select(Expense)
        .where(Expense.building_id == opened.building.id)
        .order_by(Expense.spent_on.desc(), Expense.label, Expense.id)
    )
    return [{"id": row.id, **summary(row)} for row in rows]


@router.post("/expenses/preview")
def preview_expense(
    body: ExpenseBody, building: Writing, session: DatabaseSession
) -> dict[str, Any]:
    """The same as when it is written, and what may still pay for it. Nothing is kept."""
    expense = new_expense(building, body)
    entries = entries_of(session, building.id)
    return {
        **explained(expense),
        "coverage": coverage(entries, body.part, body.spent_on),
    }


@router.post("/expenses", status_code=201)
def add_expense(
    body: ExpenseBody, building: Writing, session: DatabaseSession
) -> dict[str, UUID]:
    count = session.scalar(
        select(func.count(Expense.id)).where(Expense.building_id == building.id)
    )
    if (count or 0) >= MAX_EXPENSES:
        raise problem(409, "full", f"a building holds {MAX_EXPENSES} expenses")
    expense = new_expense(building, body)
    session.add(expense)
    session.commit()
    return {"id": expense.id}


def _expense(session: Session, building: Building, identifier: UUID) -> Expense:
    expense = session.scalar(
        select(Expense)
        .where(Expense.id == identifier, Expense.building_id == building.id)
        .options(undefer(Expense.parts))
    )
    if expense is None:
        raise problem(404, "not_found", "this expense does not exist")
    return expense


@router.get("/expenses/{identifier}")
def read_expense(
    identifier: UUID, opened: Reading, session: DatabaseSession
) -> dict[str, Any]:
    expense = _expense(session, opened.building, identifier)
    return {"id": expense.id, **explained(expense)}


@router.delete("/expenses/{identifier}", status_code=204)
def delete_expense(
    identifier: UUID, building: Writing, session: DatabaseSession
) -> None:
    session.delete(_expense(session, building, identifier))
    session.commit()


@router.get("/years/{year}")
def read_year(
    year: Annotated[int, Path(ge=1900, le=2100)],
    opened: Reading,
    session: DatabaseSession,
) -> dict[str, Any]:
    """What each lot owes for a calendar year: the lines and the columns add up to the total."""
    rows = session.scalars(
        select(Expense)
        .where(
            Expense.building_id == opened.building.id,
            Expense.spent_on.between(date(year, 1, 1), date(year, 12, 31)),
        )
        .order_by(Expense.spent_on, Expense.label, Expense.id)
        .options(undefer(Expense.parts))
    ).all()
    # A lot that was removed keeps the name that it had.
    names = {part["lot"]: part["name"] for row in rows for part in row.parts}
    names |= {lot["id"]: lot["name"] for lot in opened.building.lots}
    totals = dict.fromkeys(names, 0)
    for row in rows:
        for part in row.parts:
            totals[part["lot"]] += part["cents"]
    return {
        "year": year,
        "cents": sum(row.cents for row in rows),
        "lots": [
            {"id": number, "name": names[number], "cents": cents}
            for number, cents in sorted(totals.items())
        ],
        "expenses": [
            {
                "id": row.id,
                **summary(row),
                "parts": {part["lot"]: part["cents"] for part in row.parts},
            }
            for row in rows
        ],
    }
