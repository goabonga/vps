# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What a dish holds, through its ingredients and the recipes that it uses.

Nothing here knows about the database. The rule of the whole module: when something is not
known, it is said, and never left out.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from functools import cached_property
from uuid import UUID

from vps_api.quatorze.allergens import ordered


@dataclass(frozen=True)
class Ingredient:
    """confirmed: someone read the label and said what it holds. Until then, contains and
    traces are only suggestions."""

    id: UUID
    name: str
    contains: tuple[str, ...] = ()
    traces: tuple[str, ...] = ()
    confirmed: bool = False


@dataclass(frozen=True)
class Recipe:
    """parts: the ids of its ingredients and of the recipes that it uses.
    traces: what may get in it while it is prepared.
    to_review: something it uses changed since someone looked at it."""

    id: UUID
    name: str
    parts: tuple[UUID, ...] = ()
    traces: tuple[str, ...] = ()
    to_review: bool = False


class State(StrEnum):
    # An ingredient is not confirmed, or a recipe has none.
    TO_CHECK = "to_check"
    TO_REVIEW = "to_review"
    READY = "ready"


# For each allergen, the names of the ingredients and recipes that bring it.
Origins = Mapping[str, tuple[str, ...]]


@dataclass(frozen=True)
class Result:
    """unconfirmed: the ingredients to confirm. empty: the recipes without any ingredient,
    of which nothing can be said."""

    contains: Origins = field(default_factory=dict)
    traces: Origins = field(default_factory=dict)
    unconfirmed: tuple[str, ...] = ()
    empty: tuple[str, ...] = ()

    @property
    def complete(self) -> bool:
        return not self.unconfirmed and not self.empty


class CycleError(ValueError):
    """A recipe that uses itself, maybe through others."""

    def __init__(self, names: list[str]) -> None:
        super().__init__(" > ".join(names))
        self.names = names


def merge(origins: Iterable[Origins]) -> dict[str, tuple[str, ...]]:
    names: dict[str, dict[str, None]] = {}
    for origin in origins:
        for code, sources in origin.items():
            names.setdefault(code, {}).update(dict.fromkeys(sources))
    return {code: tuple(names[code]) for code in ordered(names)}


class Book:
    """The ingredients and the recipes of a kitchen."""

    def __init__(
        self, ingredients: Iterable[Ingredient], recipes: Iterable[Recipe]
    ) -> None:
        self.ingredients = {ingredient.id: ingredient for ingredient in ingredients}
        self.recipes = {recipe.id: recipe for recipe in recipes}

    @cached_property
    def _results(self) -> dict[UUID, Result]:
        """Every recipe, each one after the ones that it uses. Raises CycleError."""
        results: dict[UUID, Result] = {}
        for start in self.recipes:
            # Without recursion: the depth is the one that a visitor chose.
            path = [start] if start not in results else []
            while path:
                recipe = self.recipes[path[-1]]
                waited = next(
                    (p for p in recipe.parts if p in self.recipes and p not in results),
                    None,
                )
                if waited is None:
                    results[recipe.id] = self._gather(recipe, results)
                    path.pop()
                elif waited in path:
                    loop = [*path[path.index(waited) :], waited]
                    raise CycleError([self.recipes[id].name for id in loop])
                else:
                    path.append(waited)
        return results

    def _gather(self, recipe: Recipe, results: Mapping[UUID, Result]) -> Result:
        used = [results[part] for part in recipe.parts if part in self.recipes]
        # A part that is neither is an error (KeyError), not a part without allergens.
        held = [self.ingredients[p] for p in recipe.parts if p not in self.recipes]
        contains = merge(
            [
                *({code: (i.name,) for code in i.contains} for i in held),
                *(result.contains for result in used),
            ]
        )
        traces = merge(
            [
                *({code: (i.name,) for code in i.traces} for i in held),
                *(result.traces for result in used),
                {code: (recipe.name,) for code in recipe.traces},
            ]
        )
        unconfirmed = [i.name for i in held if not i.confirmed]
        unconfirmed += [name for result in used for name in result.unconfirmed]
        empty = [name for result in used for name in result.empty]
        if not recipe.parts:
            empty.append(recipe.name)
        return Result(
            contains=contains,
            # What is in the dish is no longer a trace.
            traces={
                code: names for code, names in traces.items() if code not in contains
            },
            unconfirmed=tuple(dict.fromkeys(unconfirmed)),
            empty=tuple(dict.fromkeys(empty)),
        )

    def check(self) -> None:
        """Raises CycleError when a recipe uses itself."""
        _ = self._results

    def result(self, recipe: UUID) -> Result:
        return self._results[recipe]

    def state(self, recipe: UUID) -> State:
        if not self.result(recipe).complete:
            return State.TO_CHECK
        if self.recipes[recipe].to_review:
            return State.TO_REVIEW
        return State.READY

    def users(self, part: UUID) -> set[UUID]:
        """Every recipe that uses this ingredient or this recipe, directly or not."""
        found: set[UUID] = set()
        waiting = [part]
        while waiting:
            part = waiting.pop()
            for recipe in self.recipes.values():
                if part in recipe.parts and recipe.id not in found:
                    found.add(recipe.id)
                    waiting.append(recipe.id)
        return found
