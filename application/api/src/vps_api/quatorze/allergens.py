# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The 14 allergens of the annex II of the regulation (EU) 1169/2011.

A code is a family (`milk`), or a family and the kind that the regulation names
(`gluten:wheat`, `nuts:almond`): someone may be allergic to one kind only.
"""

from collections.abc import Iterable

# In the order of the regulation, with the kinds that it names.
FAMILIES: dict[str, tuple[str, ...]] = {
    "gluten": ("wheat", "rye", "barley", "oats"),
    "crustaceans": (),
    "eggs": (),
    "fish": (),
    "peanuts": (),
    "soybeans": (),
    "milk": (),
    "nuts": (
        "almond",
        "hazelnut",
        "walnut",
        "cashew",
        "pecan",
        "brazil",
        "pistachio",
        "macadamia",
    ),
    "celery": (),
    "mustard": (),
    "sesame": (),
    "sulphites": (),
    "lupin": (),
    "molluscs": (),
}

CODES: tuple[str, ...] = tuple(
    code
    for family, kinds in FAMILIES.items()
    for code in (family, *(f"{family}:{kind}" for kind in kinds))
)
_ORDER = {code: position for position, code in enumerate(CODES)}


def ordered(codes: Iterable[str]) -> list[str]:
    """Each code once, in the order of the regulation. An unknown code is an error."""
    unique = set(codes)
    if unknown := unique - _ORDER.keys():
        raise ValueError(f"unknown allergens: {', '.join(sorted(unknown))}")
    return sorted(unique, key=_ORDER.__getitem__)


def family(code: str) -> str:
    """The one of the 14 allergens that a code belongs to."""
    return code.partition(":")[0]


def missing(declared: Iterable[str], expected: Iterable[str]) -> list[str]:
    """What is expected and not declared.

    A family that is expected without its kind is there with any of its kinds, and a kind
    is there when its family is declared without a kind.
    """
    declared = set(declared)
    families = {family(code) for code in declared}
    return ordered(
        code
        for code in set(expected)
        if code not in declared
        and family(code) not in declared
        and (":" in code or code not in families)
    )
