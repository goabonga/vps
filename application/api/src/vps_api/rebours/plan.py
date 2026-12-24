# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What a grower writes: the promise, the beds, and what happened during the season.

Everything is bounded: a plan is computed at each change, so its size is the cost of the answer.
"""

from datetime import date, timedelta
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from vps_api.rebours.catalog import CROPS

MAX_LINES = 30
MAX_CHANGES = 100
MAX_WEEKS = 53


def monday_of(day: date) -> date:
    """The weeks are named by their Monday."""
    return day - timedelta(days=day.weekday())


def _text(value: str) -> str:
    """A text on one line, without the characters that nobody sees."""
    line = " ".join(value.split())
    if not line.isprintable():
        raise ValueError("invisible characters are not accepted")
    return line


def _known(value: str) -> str:
    if value not in CROPS:
        raise ValueError("this vegetable is not known")
    return value


def _day(value: str) -> str:
    """A day of every year, as MM-DD."""
    try:
        date.fromisoformat(f"2001-{value}")
    except ValueError:
        raise ValueError("a day is written MM-DD, and exists every year") from None
    return value


Week = Annotated[
    date, Field(ge=date(2020, 1, 1), le=date(2100, 1, 1)), AfterValidator(monday_of)
]
Day = Annotated[str, Field(pattern=r"^[0-9]{2}-[0-9]{2}$"), AfterValidator(_day)]
Name = Annotated[str, Field(max_length=60), AfterValidator(_text)]
Id = Annotated[str, Field(pattern=r"^[a-z0-9]{1,16}$")]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Farm(Model):
    name: Name = ""
    first: Week
    last: Week
    baskets: Annotated[int, Field(ge=1, le=500)]
    # Below that number of vegetables, a basket is thin.
    variety: Annotated[int, Field(ge=1, le=15)] = 5
    beds: Annotated[int, Field(ge=0, le=100)]
    tunnel_beds: Annotated[int, Field(ge=0, le=40)] = 0
    bed_metres: Annotated[int, Field(ge=3, le=200)]
    bed_centimetres: Annotated[int, Field(ge=30, le=300)] = 80
    # What is taken away from every yield, for the ordinary losses.
    margin: Annotated[int, Field(ge=0, le=60)] = 15
    last_frost: Literal["04-10", "04-20", "04-30", "05-10"] = "04-20"
    first_frost: Literal["10-10", "10-20", "10-30", "11-10"] = "10-30"
    # How many weeks a tunnel gains, in spring and in autumn.
    tunnel_weeks: Annotated[int, Field(ge=0, le=10)] = 4

    @model_validator(mode="after")
    def one_season(self) -> "Farm":
        if not 0 <= (self.last - self.first).days < 7 * MAX_WEEKS:
            raise ValueError("the season ends after it starts, within a year")
        return self


class Custom(Model):
    """What the grower knows better than the catalogue."""

    yield_grams: Annotated[int, Field(ge=50, le=50_000)] | None = None
    days: Annotated[int, Field(ge=7, le=350)] | None = None
    nursery: Annotated[int, Field(ge=0, le=20)] | None = None
    hold: Annotated[int, Field(ge=1, le=40)] | None = None
    store: Annotated[int, Field(ge=0, le=40)] | None = None
    start: Day | None = None
    end: Day | None = None


class Line(Model):
    """One vegetable of the promise."""

    id: Id
    crop: Annotated[str, Field(max_length=20), AfterValidator(_known)]
    # Grams in each basket.
    portion: Annotated[int, Field(ge=10, le=5000)]
    first: Week
    last: Week
    # 1: every week, 2: every other week...
    every: Annotated[int, Field(ge=1, le=4)] = 1
    tunnel: bool = False
    custom: Custom = Custom()

    @model_validator(mode="after")
    def in_order(self) -> "Line":
        if self.last < self.first:
            raise ValueError("a vegetable is promised until a week after the first one")
        return self


class Change(Model):
    """What happened to one planting. It names the week that was planned for it, so that a
    change of the promise never moves an accident to another planting."""

    id: Id
    line: Id
    rank: Annotated[int, Field(ge=1, le=60)]
    planned: Week


class Late(Change):
    kind: Literal["late"]
    weeks: Annotated[int, Field(ge=1, le=20)]


class Lost(Change):
    kind: Literal["lost"]
    week: Week
    percent: Annotated[int, Field(ge=5, le=100)]


class Place(Change):
    """The grower chooses the first bed of a planting."""

    kind: Literal["place"]
    bed: Annotated[int, Field(ge=1, le=100)]


class Resow(Model):
    """A planting added during the season."""

    kind: Literal["resow"]
    id: Id
    line: Id
    planned: Week
    quarters: Annotated[int, Field(ge=1, le=400)]


AnyChange = Annotated[Late | Lost | Place | Resow, Field(discriminator="kind")]


class Plan(Model):
    farm: Farm
    lines: Annotated[list[Line], Field(max_length=MAX_LINES)] = []
    changes: Annotated[list[AnyChange], Field(max_length=MAX_CHANGES)] = []
    # The week of the grower. Empty: the one of today.
    now: Week | None = None

    @model_validator(mode="after")
    def coherent(self) -> "Plan":
        lines = {line.id for line in self.lines}
        changes = {change.id for change in self.changes}
        if len(lines) < len(self.lines) or len(changes) < len(self.changes):
            raise ValueError("an identifier is used twice")
        if any(change.line not in lines for change in self.changes):
            raise ValueError("a change names a vegetable that is not promised")
        return self
