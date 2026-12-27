# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The whole building in one file, for the next volunteer."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import undefer

from vps_api.building_log import access
from vps_api.building_log.access import Reading
from vps_api.building_log.buildings import create
from vps_api.building_log.entries import (
    MAX_ENTRIES,
    EntryBody,
    entries_of,
    new_entry,
)
from vps_api.building_log.expenses import (
    MAX_CENTS,
    MAX_EXPENSES,
    Details,
    shared,
    summary,
)
from vps_api.building_log.limits import problem
from vps_api.building_log.shares import MAX_LOTS, Share, SharesBody, check, numbers_of
from vps_api.building_log.texts import Body, Day, Identifier, Name
from vps_api.database import DatabaseSession
from vps_bdd.models.building_log import Expense

router = APIRouter()

FORMAT = "main-courante"
# A full building: 500 expenses between 50 lots.
MAX_FILE = 4 * 1024 * 1024


class SharedPart(Body):
    lot: Identifier
    name: Name
    share: Share
    cents: Annotated[int, Field(strict=True, ge=-MAX_CENTS, le=MAX_CENTS)]


class SharedExpense(Details):
    key_name: Name
    parts: Annotated[list[SharedPart], Field(min_length=1, max_length=MAX_LOTS)]


class Handover(Body):
    format: Literal["main-courante"]
    version: Literal[1]
    exported_on: Day
    name: Name
    shares: SharesBody
    entries: Annotated[list[EntryBody], Field(max_length=MAX_ENTRIES)]
    expenses: Annotated[list[SharedExpense], Field(max_length=MAX_EXPENSES)]


@router.get("/handover")
def read_handover(opened: Reading, session: DatabaseSession) -> dict[str, Any]:
    """Everything that the building holds, without its links."""
    building = opened.building
    expenses = session.scalars(
        select(Expense)
        .where(Expense.building_id == building.id)
        .order_by(Expense.spent_on, Expense.label, Expense.id)
        .options(undefer(Expense.parts))
    )
    return {
        "format": FORMAT,
        "version": 1,
        "exported_on": access.today(),
        "name": building.name,
        "shares": {"lots": building.lots, "keys": building.keys},
        "entries": [line.model_dump() for _, line in entries_of(session, building.id)],
        "expenses": [{**summary(row), "parts": row.parts} for row in expenses],
    }


@router.post("/buildings/handover", status_code=201)
def take_over(
    body: Handover, request: Request, session: DatabaseSession
) -> dict[str, str]:
    """A new building, with its own link. The file is not believed: every sum is done again."""
    check(body.shares)
    for expense in body.expenses:
        lots = [part.model_dump(exclude={"cents"}) for part in expense.parts]
        if len({lot["lot"] for lot in lots}) < len(lots):
            raise problem(422, "wrong_sum", "a lot is twice in an expense")
        given = [part.model_dump() for part in expense.parts]
        if not sum(lot["share"] for lot in lots) or given != shared(
            expense.cents, lots
        ):
            raise problem(422, "wrong_sum", "the parts of an expense are not right")
    numbers = [part.lot for expense in body.expenses for part in expense.parts]
    for number in numbers_of(body.shares):
        if number is None:
            raise problem(422, "invalid", "a lot or a key has no number")
        numbers.append(number)
    building, answer = create(request, session, body.name)
    shares = body.shares.model_dump()
    building.lots, building.keys = shares["lots"], shares["keys"]
    building.next_id = max(numbers, default=0) + 1
    session.add_all(new_entry(building, line) for line in body.entries)
    session.add_all(
        Expense(building_id=building.id, **expense.model_dump())
        for expense in body.expenses
    )
    session.commit()
    return answer
