# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""An invented kitchen, to look around. It is marked as an example everywhere, its public
page included, and it is deleted after a week."""

from uuid import UUID

from sqlalchemy.orm import Session

from vps_api.quatorze import catalogue, sheets
from vps_api.quatorze.schemas import IngredientIn, NewRecipe, PartIn
from vps_api.quatorze.store import Pantry, create_kitchen

# What the starter list says of an ingredient is not enough for these ones.
SUPPLIERS = {
    "Wheat flour": "Example Mill",
    "Vegetable stock": "Example Brand",
    "Dark chocolate": "Example Brand",
}
TRACES = {"Dark chocolate": ["milk", "nuts"], "Wheat flour": ["soybeans"]}
# name, section (none for a base), what it uses.
RECIPES = [
    ("House vinaigrette", None, "Mustard, Wine vinegar, Rapeseed oil, Salt"),
    ("House shortcrust", None, "Wheat flour, Butter, Egg, Salt"),
    ("Bechamel", None, "Butter, Wheat flour, Milk, Nutmeg"),
    ("Leeks in vinaigrette", "Starters", "Leek, House vinaigrette, Egg, Parsley"),
    ("Squash soup", "Starters", "Squash, Onion, Vegetable stock, Cream"),
    ("Leek quiche", "Mains", "House shortcrust, Leek, Egg, Cream, Comté"),
    ("Cod gratin", "Mains", "Cod, Bechamel, Potato, Emmental"),
    ("Fruit salad", "Desserts", "Apple, Pear, Orange, Mint"),
    (
        "Chocolate fondant",
        "Desserts",
        "Dark chocolate, Butter, Egg, Sugar, Ground almonds",
    ),
]
CHANGED = "Vegetable stock"


def create_example(session: Session) -> str:
    """A published menu, then an ingredient whose product changed. Gives its secret."""
    kitchen, secret = create_kitchen(
        session, "The Example Bistro", "Menu", example=True
    )
    pantry = Pantry.of(session, kitchen)
    (menu,) = pantry.menus
    for name, section, uses in RECIPES:
        names = uses.split(", ")
        for used in names:
            if used not in {r.name for r in pantry.recipes.values()}:
                add_confirmed(pantry, used)
        by_name = {catalogue.key(r.name): r.id for r in pantry.recipes.values()}
        parts = [part(by_name.get(catalogue.key(used)), used) for used in names]
        pantry.add_recipe(
            NewRecipe(
                name=name,
                dish=section is not None,
                parts=parts,
                menu=menu if section else None,
                section=section or "",
            )
        )
    draft = pantry.draft(pantry.menu(menu), pantry.book())
    pantry.publish(menu, sheets.digest(draft))
    changed = next(i for i in pantry.ingredients.values() if i.name == CHANGED)
    pantry.change_ingredient(
        changed.id,
        IngredientIn(
            name=changed.name,
            contains=changed.contains,
            traces=changed.traces,
            confirmed=False,
        ),
    )
    return secret


def part(recipe: UUID | None, name: str) -> PartIn:
    return PartIn(recipe=recipe) if recipe else PartIn(name=name)


def add_confirmed(pantry: Pantry, name: str) -> None:
    if pantry.named(name):
        return
    ingredient = pantry.add_ingredient(name)
    pantry.change_ingredient(
        ingredient.id,
        IngredientIn(
            name=name,
            supplier=SUPPLIERS.get(name, ""),
            contains=ingredient.contains,
            traces=TRACES.get(name, []),
            confirmed=True,
        ),
    )
