# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Postal codes and towns, to measure distances without asking anybody.

postcodes.csv has a line for each postal code of France: its department, the middle of its
communes weighed by their inhabitants, and those that have 2,000 inhabitants or more. It
comes from https://geo.api.gouv.fr (Licence Ouverte 2.0). Distances are as the crow flies.
"""

import math
from collections import defaultdict
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

from vps_api.veillee.words import plain


@dataclass(frozen=True)
class Spot:
    postcode: str
    department: str
    latitude: float
    longitude: float
    towns: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class Town:
    name: str
    postcode: str
    department: str
    people: int


@cache
def spots() -> dict[str, Spot]:
    lines = files(__package__).joinpath("postcodes.csv").read_text("utf-8")
    found = {}
    for line in lines.splitlines():
        postcode, department, latitude, longitude, towns = line.split(";")
        found[postcode] = Spot(
            postcode,
            department,
            float(latitude),
            float(longitude),
            tuple(
                (name, int(people))
                for name, _, people in (t.partition(":") for t in towns.split("|") if t)
            ),
        )
    return found


def same_name(name: str) -> str:
    """How a name is compared: "St-Étienne" is "saint etienne"."""
    words = plain(name).replace("-", " ").replace("'", " ").split()
    return " ".join({"st": "saint", "ste": "sainte"}.get(w, w) for w in words)


@cache
def towns() -> dict[str, tuple[Town, ...]]:
    """The towns of each name, the largest first."""
    found: dict[str, dict[str, Town]] = defaultdict(dict)
    for spot in spots().values():
        for name, people in spot.towns:
            town = Town(name, spot.postcode, spot.department, people)
            found[same_name(name)].setdefault(spot.department, town)
    return {
        name: tuple(sorted(same.values(), key=lambda town: -town.people))
        for name, same in found.items()
    }


def kilometres(one: Spot, other: Spot) -> int:
    first, second = math.radians(one.latitude), math.radians(other.latitude)
    width = math.radians(other.longitude - one.longitude)
    value = (
        math.sin((second - first) / 2) ** 2
        + math.cos(first) * math.cos(second) * math.sin(width / 2) ** 2
    )
    return round(2 * 6371 * math.asin(math.sqrt(min(1.0, value))))


def find(postcode: str | None, text: str, departments: list[str]) -> Spot | None:
    """The spot of a place of a notice.

    A code that is only for mail (CEDEX) is not on the map: the name of the town, in the same
    department, says where it is.
    """
    if postcode and (spot := spots().get(postcode)):
        return spot
    wanted = {*departments, *([postcode[:2]] if postcode else [])}
    words = same_name(text).replace(",", " ").split()[:40]
    for size in range(min(6, len(words)), 0, -1):
        for start in range(len(words) - size + 1):
            for town in towns().get(" ".join(words[start : start + size]), ()):
                if town.department in wanted:
                    return spots()[town.postcode]
    return None


def departments_within(centre: Spot, radius: int) -> list[str]:
    """The departments that have a commune in the circle."""
    return sorted(
        {s.department for s in spots().values() if kilometres(centre, s) <= radius}
    )
