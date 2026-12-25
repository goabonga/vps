# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Reads one published result: what the laboratory wrote, and the threshold it is held to.

The published number is not enough: "<0,05", "N.M." and "TRACES" all come with the number 0, and
an uncountable result with 1.11. Only the text tells them apart, so only the text is read.
"""

import re
from dataclasses import dataclass
from typing import Literal

Kind = Literal[
    "value",  # a number
    "below",  # less than what the laboratory can measure
    "over",  # more than what it can count
    "found",  # there, without a number
    "absent",  # looked for, and not there
    "text",  # words, such as "Aspect normal"
    "missing",  # not measured, or not readable: it tells nothing about the water
]
Verdict = Literal[
    "above",  # out of the threshold
    "within",
    "undecided",  # the result does not allow to tell
    "none",  # no threshold, or nothing to compare
]

NUMBER = r"(-?(?:\d+[.,]?\d*|[.,]\d+))"
RESULT = re.compile(rf"([<>]?)\s*{NUMBER}")
BOUND = re.compile(rf"(<=|>=)\s*{NUMBER}")
MISSING = {"", "?", "N.M.", "N.D.", "ILLISIBL", "NON MESURE", "NON MESURÉ"}
# What is counted, bacteria for the most: "less than 1" is none.
COUNTED = re.compile(r"(?:n|npp|ufc)(?:\(\w+\))?/", re.IGNORECASE)


@dataclass(frozen=True)
class Result:
    kind: Kind
    number: float | None = None


@dataclass(frozen=True)
class Bound:
    """What a result must stay within. Both ends are allowed values."""

    low: float | None
    high: float | None
    unit: str


def number(text: str) -> float:
    return float(text.replace(",", "."))


def read_result(text: str | None, coded: float | None = None) -> Result:
    """Reads the text of the laboratory; coded is the number published beside it.

    That number is only used for words, which it ranks: "Eau agressive" is 4 on a scale whose
    reference is from 1 to 2.
    """
    text = (text or "").strip()
    upper = text.upper()
    if upper in MISSING:
        return Result("missing")
    if upper == "<SEUIL":
        # Below a threshold that is not published.
        return Result("below")
    if upper == "INCOMPT.":
        return Result("over")
    if upper in ("PRESENCE", "TRACES"):
        return Result("found")
    if upper == "ABSENCE":
        return Result("absent", 0)
    if match := RESULT.fullmatch(text):
        kinds: dict[str, Kind] = {"<": "below", ">": "over", "": "value"}
        return Result(kinds[match[1]], number(match[2]))
    return Result("text", coded)


def read_bound(text: str | None) -> Bound | None:
    """Reads "<=0,1 µg/L" or ">=6,5 et <=9 unité pH"."""
    text = (text or "").strip()
    ends = {match[1]: number(match[2]) for match in BOUND.finditer(text)}
    if not ends:
        return None
    unit = BOUND.sub("", text).strip().removeprefix("et ").strip()
    return Bound(ends.get(">="), ends.get("<="), unit)


def compare(result: Result, bound: Bound | None, unit: str) -> Verdict:
    """Holds a result to a threshold, and says when it cannot be done."""
    if bound is None or result.kind == "missing":
        return "none"
    if result.kind == "text" and result.number is None:
        return "none"
    if bound.unit.casefold() != unit.strip().casefold():
        return "undecided"
    low, high, found = bound.low, bound.high, result.number
    if result.kind == "over":
        # An uncountable result has no number, but it is more than none.
        beyond = high is not None and (found or 0) >= high
        return "above" if beyond else "undecided"
    if result.kind == "found":
        # Present, where nothing is allowed.
        return "above" if high == 0 else "undecided"
    if found is None:
        return "undecided"
    if result.kind == "below":
        if high == 0 and found <= 1 and COUNTED.match(unit):
            return "within"
        if low is not None and found > low:
            return "undecided"
        if low is not None:
            return "above"
        return "within" if high is None or found <= high else "undecided"
    under = low is not None and found < low
    over = high is not None and found > high
    return "above" if under or over else "within"
