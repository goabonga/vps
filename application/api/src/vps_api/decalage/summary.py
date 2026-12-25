# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What a summary holds. It has no half-hour and no day: only months, and what was asked."""

from datetime import date
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from vps_api.decalage.grid import Prices, Strict

# A month has at most 31 days of 48 half-hours, and an hour more in October.
Slots = Annotated[int, Field(ge=1, le=1490)]
WattHours = Annotated[int, Field(ge=0, le=60_000_000)]
Minute = Annotated[int, Field(ge=0, le=1440)]
# Each energy is rounded to 1 Wh.
ROUNDING = 200


class Range(Strict):
    """Hours of the clock, in minutes since midnight. It may go over midnight."""

    # "from" is a word of Python.
    from_: Minute = Field(alias="from")
    to: Minute


Ranges = Annotated[list[Range], Field(max_length=6)]


class OffPeak(Strict):
    winter: Ranges
    summer: Ranges


class Month(Strict):
    month: str = Field(pattern=r"^20[0-9]{2}-(0[1-9]|1[0-2])$")
    slots: Slots
    estimated: WattHours
    peak: WattHours
    off: WattHours
    tempo: tuple[WattHours, WattHours, WattHours, WattHours, WattHours, WattHours]

    @model_validator(mode="after")
    def same_energy(self) -> Self:
        """Every option counts the same energy."""
        total = self.peak + self.off
        if abs(total - sum(self.tempo)) > ROUNDING or self.estimated > total + ROUNDING:
            raise ValueError("the energies of the options are not the same")
        return self


Months = Annotated[list[Month], Field(min_length=1, max_length=13)]


class Habit(Strict):
    kind: Literal["water", "car", "washing", "other"]
    kwh: float = Field(gt=0, le=100)
    minutes: int = Field(ge=30, le=480, multiple_of=30)
    from_: Minute = Field(alias="from")
    to: Minute
    per_week: int = Field(ge=1, le=7)
    # On how many of the measured days the use was found.
    found: int = Field(ge=0, le=366)
    looked: int = Field(ge=0, le=366)


class SummaryContent(Strict):
    version: Literal[1]
    kva: Literal[3, 6, 9, 12, 15, 18, 24, 30, 36]
    off_peak: OffPeak
    # The energy as it was used, then with the habits moved.
    before: Months
    after: Months
    habits: list[Habit] = Field(max_length=6)
    prices: Prices
    # The grid that the prices come from, and whether the user changed them.
    grid: date
    edited: bool

    @model_validator(mode="after")
    def same_months(self) -> Self:
        """Moving a habit changes neither the period nor the energy."""
        names = [one.month for one in self.before]
        if names != sorted(set(names)) or names != [one.month for one in self.after]:
            raise ValueError("the months are not the same")
        before, after = (
            sum(one.peak + one.off for one in months)
            for months in (self.before, self.after)
        )
        if abs(before - after) > ROUNDING * len(names):
            raise ValueError("the energy is not the same")
        return self


class SummaryLink(Strict):
    """The secret is only given once."""

    secret: str
    expires_on: date


class SummaryView(Strict):
    content: SummaryContent
    created_on: date
    expires_on: date
