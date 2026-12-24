# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the page sends. Everything has a size."""

from datetime import date
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, model_validator

MAX_STOCK = 100_000
MAX_LINES = 40


def _line(text: str) -> str:
    """A text on one line, without the characters that nobody sees."""
    line = " ".join(text.split())
    if not line.isprintable():
        raise ValueError("invisible characters are not accepted")
    return line


def _not_empty(text: str) -> str:
    if not text:
        raise ValueError("a text is needed")
    return text


OneLine = AfterValidator(_line)
NotEmpty = AfterValidator(_not_empty)
Name = Annotated[str, Field(max_length=80), OneLine, NotEmpty]
Label = Annotated[str, Field(max_length=40), OneLine, NotEmpty]
Person = Annotated[str, Field(max_length=60), OneLine]
Note = Annotated[str, Field(max_length=300), OneLine]
Phone = Annotated[str, Field(max_length=24, pattern=r"^[0-9+(). -]*$"), OneLine]
Day = Annotated[date, Field(ge=date(2000, 1, 1), le=date(2100, 1, 1))]
Count = Annotated[int, Field(ge=0, le=MAX_STOCK)]
Some = Annotated[int, Field(ge=1, le=MAX_STOCK)]


class NewShed(BaseModel):
    name: Name


class ItemBody(BaseModel):
    name: Name
    stock: Count


class CrateBody(BaseModel):
    label: Label


class HoldBody(BaseModel):
    """Equipment put aside."""

    id: UUID
    item_id: UUID
    quantity: Some
    reason: Literal["dirty", "broken", "missing"]
    until: Day | None = None
    note: Annotated[str, Field(max_length=200), OneLine] = ""


class LiftBody(BaseModel):
    """Some of a hold is ready again, or gone for good.

    held is what the page showed: a request sent twice does not lift twice.
    """

    held: Some
    quantity: Some
    gone: bool = False


class PerItem(BaseModel):
    item_id: UUID


class Wanted(PerItem):
    count: Some


class Counted(PerItem):
    count: Count


class Returned(PerItem):
    good: Count = 0
    dirty: Count = 0
    broken: Count = 0
    missing: Count = 0

    @property
    def total(self) -> int:
        return self.good + self.dirty + self.broken + self.missing


def _once[T: PerItem](lines: list[T]) -> list[T]:
    if len({line.item_id for line in lines}) != len(lines):
        raise ValueError("an item is there twice")
    return lines


type Lines[T: PerItem] = Annotated[
    list[T], Field(min_length=1, max_length=MAX_LINES), AfterValidator(_once)
]


class LoanBody(BaseModel):
    borrower: Name
    contact: Person = ""
    phone: Phone = ""
    first_day: Day
    last_day: Day
    lines: Lines[Wanted]

    @model_validator(mode="after")
    def in_order(self) -> Self:
        if self.last_day < self.first_day:
            raise ValueError("the last day comes before the first one")
        return self


class ExtendBody(BaseModel):
    last_day: Day


class DepartureBody(BaseModel):
    id: UUID
    lines: Lines[Counted]
    note: Note = ""


class ReturnBody(BaseModel):
    id: UUID
    lines: Lines[Returned]
    note: Note = ""


class SignatureBody(BaseModel):
    signer: Annotated[str, Field(max_length=60), OneLine, NotEmpty]
    remark: Note = ""
