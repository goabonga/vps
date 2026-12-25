# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the api accepts and answers."""

import unicodedata
from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from vps_api.quatorze.allergens import ordered
from vps_api.quatorze.recipes import State
from vps_api.quatorze.sheets import Change, Content, PublicDish
from vps_bdd.models.quatorze import NAME


def clean(text: str) -> str:
    """Without the characters that nobody sees, some of which turn the text around."""
    text = unicodedata.normalize("NFC", text)
    spaced = (" " if c.isspace() else c for c in text)
    shown = "".join(c for c in spaced if unicodedata.category(c)[0] != "C")
    text = " ".join(shown.split())
    # The normal form of a few characters is longer.
    if len(text) > NAME:
        raise ValueError(f"at most {NAME} characters")
    return text


def named(text: str) -> str:
    text = clean(text)
    if not any(c.isalnum() for c in text):
        raise ValueError("a name needs a letter or a number")
    return text


Name = Annotated[str, Field(max_length=NAME), AfterValidator(named)]
Text = Annotated[str, Field(max_length=NAME), AfterValidator(clean)]
Codes = Annotated[list[str], Field(max_length=40), AfterValidator(ordered)]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class KitchenIn(Payload):
    """menu: the name of its first menu."""

    name: Name
    menu: Name = "Menu"


class KitchenName(Payload):
    name: Name


class IngredientName(Payload):
    name: Name


class IngredientIn(Payload):
    """confirmed: this person read the label.
    acknowledged: and knows that the starter list expects more allergens."""

    name: Name
    supplier: Text = ""
    contains: Codes
    traces: Codes
    confirmed: bool
    acknowledged: bool = False


class PartIn(Payload):
    """One of them. name: an ingredient, created to confirm when the kitchen has none."""

    ingredient: UUID | None = None
    recipe: UUID | None = None
    name: Name | None = None

    @model_validator(mode="after")
    def one(self) -> "PartIn":
        if sum(v is not None for v in (self.ingredient, self.recipe, self.name)) != 1:
            raise ValueError("a part is an ingredient, a recipe or a name")
        return self


class RecipeIn(Payload):
    name: Name
    dish: bool
    traces: Codes = []
    parts: Annotated[list[PartIn], Field(max_length=60)]


class NewRecipe(RecipeIn):
    """menu: where to add the dish."""

    menu: UUID | None = None
    section: Text = ""


class Seen(Payload):
    """What the person had on the screen when they approved it."""

    contains: Codes
    traces: Codes


class DishIn(Payload):
    recipe: UUID
    section: Text = ""


class MenuName(Payload):
    name: Name
    event_date: date | None = None


class MenuIn(MenuName):
    dishes: Annotated[list[DishIn], Field(max_length=150)]


class Approval(Payload):
    """digest: the one of the sheet that the person had on the screen."""

    digest: str


class SuggestionOut(BaseModel):
    contains: list[str]
    read_label: bool


class CatalogueEntry(SuggestionOut):
    name: str


class KitchenOut(BaseModel):
    name: str
    example: bool
    expires_on: date


class IngredientOut(BaseModel):
    """suggestion: what the starter list says, while it is to confirm."""

    id: UUID
    name: str
    supplier: str
    contains: list[str]
    traces: list[str]
    confirmed_at: datetime | None
    suggestion: SuggestionOut | None


class PartOut(BaseModel):
    ingredient: UUID | None
    recipe: UUID | None


class RecipeOut(BaseModel):
    """contains and traces: what brings each allergen. own_traces: the ones it declares."""

    id: UUID
    name: str
    dish: bool
    parts: list[PartOut]
    own_traces: list[str]
    contains: dict[str, list[str]]
    traces: dict[str, list[str]]
    state: State
    unconfirmed: list[str]
    empty: list[str]
    review_causes: list[str]


class SheetInfo(BaseModel):
    number: int
    published_at: datetime


class MenuOut(BaseModel):
    """digest: the one of the sheet that would be published now.
    current: the last published sheet says the same.
    changes: the allergens that changed since that sheet."""

    id: UUID
    code: str
    name: str
    event_date: date | None
    dishes: list[DishIn]
    digest: str
    current: bool
    changes: list[Change]
    sheets: list[SheetInfo]


class Whole(BaseModel):
    """A kitchen, whole: every change answers with it, so the page never guesses."""

    kitchen: KitchenOut
    ingredients: list[IngredientOut]
    recipes: list[RecipeOut]
    menus: list[MenuOut]


class Opened(BaseModel):
    """secret: given once, the only way back to the kitchen."""

    secret: str


class SheetOut(SheetInfo):
    """replaced_at: when the next version was published."""

    replaced_at: datetime | None
    content: Content


class PublicSheet(SheetInfo):
    kitchen: str
    menu: str
    event_date: date | None
    example: bool
    dishes: list[PublicDish]
