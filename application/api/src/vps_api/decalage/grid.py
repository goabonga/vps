# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The prices of the regulated tariff, with taxes, as the regulator publishes them.

They change twice a year, on the 1st of February and on the 1st of August: grid.json is then
written again, with the date when it was read.
"""

from datetime import date
from functools import cache
from importlib.resources import files
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Subscription = Annotated[float, Field(ge=0, le=5000)]
Energy = Annotated[float, Field(ge=0, le=5)]


class Strict(BaseModel):
    """Nothing unknown is accepted, nor a number that is not one."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class BasePrice(Strict):
    subscription: Subscription
    kwh: Energy


class OffPeakPrice(Strict):
    subscription: Subscription
    peak: Energy
    off: Energy


class TempoPrice(Strict):
    subscription: Subscription
    # Peak then off-peak hours of the blue, white and red days.
    kwh: tuple[Energy, Energy, Energy, Energy, Energy, Energy]


class Prices(Strict):
    """In euros a year, and in euros per kWh. An option may not exist for a power."""

    base: BasePrice | None
    dual: OffPeakPrice
    tempo: TempoPrice | None


class PowerPrices(Prices):
    kva: int


class Grid(Strict):
    applies_from: date
    next_change: date
    read_on: date
    source: str
    source_url: str
    decision: str
    decision_url: str
    powers: list[PowerPrices]

    @model_validator(mode="after")
    def dates_in_order(self) -> Self:
        if not self.applies_from <= self.read_on < self.next_change:
            raise ValueError("the grid was read while it applied")
        return self


@cache
def grid() -> Grid:
    return Grid.model_validate_json(
        files(__package__).joinpath("grid.json").read_text()
    )
