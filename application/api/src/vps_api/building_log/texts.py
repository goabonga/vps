# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The texts and the days that the routes accept."""

from datetime import date
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field


def _line(value: str) -> str:
    """On one line, without the characters that nobody sees nor the ones that are not text."""
    line = " ".join(value.split())
    if not line.isprintable():
        raise ValueError("invisible characters are not accepted")
    return line


def _filled(value: str) -> str:
    if not value:
        raise ValueError("a text is needed")
    return value


Line = AfterValidator(_line)
Name = Annotated[str, Field(max_length=80), Line, AfterValidator(_filled)]
Short = Annotated[str, Field(max_length=120), Line]
Long = Annotated[str, Field(max_length=500), Line]
Day = Annotated[date, Field(ge=date(1900, 1, 1), le=date(2100, 12, 31))]
# An integer, and not a text or a number with a point that looks like one.
Identifier = Annotated[int, Field(strict=True, ge=1, le=1_000_000_000)]


class Body(BaseModel):
    """What is not expected is refused, not forgotten."""

    model_config = ConfigDict(extra="forbid")
