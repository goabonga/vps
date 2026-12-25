# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The kitchens in the database, and the rules that a change follows.

Every change locks its kitchen: two phones of the same team change it one after the other,
so neither a cycle nor a stale approval can slip between two of them.
"""

import hashlib
import secrets
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import cast
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from vps_api.quatorze import catalogue, recipes, sheets
from vps_api.quatorze.errors import Refused
from vps_api.quatorze.recipes import Book, CycleError, State
from vps_api.quatorze.schemas import (
    DishIn,
    IngredientIn,
    IngredientOut,
    KitchenOut,
    MenuIn,
    MenuOut,
    NewRecipe,
    PartIn,
    PartOut,
    PublicSheet,
    RecipeIn,
    RecipeOut,
    Seen,
    SheetInfo,
    SheetOut,
    SuggestionOut,
    Whole,
)
from vps_api.quatorze.sheets import Content
from vps_bdd.models.quatorze import Ingredient, Kitchen, Menu, Part, Recipe, Sheet

MAX_INGREDIENTS = 500
MAX_RECIPES = 300
MAX_MENUS = 20
# Of one menu. The oldest ones go: a kitchen that is too full to publish would be worse.
MAX_SHEETS = 100
MAX_CAUSES = 20


def now() -> datetime:
    return datetime.now(UTC)


def hashed(secret: str) -> bytes:
    """A secret has 256 random bits: it needs neither a salt nor a slow hash."""
    return hashlib.sha256(secret.encode()).digest()


def create_kitchen(
    session: Session, name: str, menu: str, example: bool = False
) -> tuple[Kitchen, str]:
    """The kitchen with an empty menu, and its secret."""
    secret = secrets.token_urlsafe(32)
    kitchen = Kitchen(name=name, secret_hash=hashed(secret), example=example)
    session.add(kitchen)
    session.flush()
    add_menu(session, kitchen, menu, None, [])
    return kitchen, secret


def freeze(session: Session) -> None:
    """To read: every query of the transaction sees the kitchen at the same moment, not half
    of a change. First thing of a transaction."""
    session.connection(execution_options={"isolation_level": "REPEATABLE READ"})


def find_kitchen(session: Session, secret: str, lock: bool) -> Kitchen:
    query = select(Kitchen).where(Kitchen.secret_hash == hashed(secret))
    kitchen = session.scalar(query.with_for_update() if lock else query)
    if kitchen is None:
        raise Refused(404, "unknown_kitchen")
    return kitchen


def change_secret(kitchen: Kitchen) -> str:
    """The link that was shared before stops working."""
    secret = secrets.token_urlsafe(32)
    kitchen.secret_hash = hashed(secret)
    return secret


def add_menu(
    session: Session,
    kitchen: Kitchen,
    name: str,
    event_date: date | None,
    dishes: list[dict[str, str]],
) -> Menu:
    menu = Menu(
        kitchen_id=kitchen.id,
        # Public, but nobody finds the page of a kitchen by trying.
        code=secrets.token_urlsafe(9),
        name=name,
        event_date=event_date,
        dishes=dishes,
    )
    session.add(menu)
    session.flush()
    return menu


@dataclass
class Pantry:
    """All that a kitchen holds, read at once."""

    session: Session
    kitchen: Kitchen
    ingredients: dict[UUID, Ingredient]
    recipes: dict[UUID, Recipe]
    parts: dict[UUID, list[UUID]]
    menus: dict[UUID, Menu]

    @classmethod
    def of(cls, session: Session, kitchen: Kitchen) -> "Pantry":
        mine = kitchen.id
        ingredients = session.scalars(
            select(Ingredient).where(Ingredient.kitchen_id == mine)
        )
        recipes = session.scalars(select(Recipe).where(Recipe.kitchen_id == mine))
        parts: dict[UUID, list[UUID]] = {}
        for part in session.scalars(
            select(Part)
            .where(Part.kitchen_id == mine)
            .order_by(Part.recipe_id, Part.position)
        ):
            # The database holds exactly one of them.
            used = cast(UUID, part.ingredient_id or part.used_id)
            parts.setdefault(part.recipe_id, []).append(used)
        menus = session.scalars(
            select(Menu).where(Menu.kitchen_id == mine).order_by(Menu.created_at)
        )
        return cls(
            session=session,
            kitchen=kitchen,
            ingredients={ingredient.id: ingredient for ingredient in ingredients},
            recipes={recipe.id: recipe for recipe in recipes},
            parts=parts,
            menus={menu.id: menu for menu in menus},
        )

    def book(self) -> Book:
        return Book(
            (
                recipes.Ingredient(
                    id=i.id,
                    name=i.name,
                    contains=tuple(i.contains),
                    traces=tuple(i.traces),
                    confirmed=i.confirmed_at is not None,
                )
                for i in self.ingredients.values()
            ),
            (
                recipes.Recipe(
                    id=r.id,
                    name=r.name,
                    parts=tuple(self.parts.get(r.id, ())),
                    traces=tuple(r.traces),
                    to_review=r.review_since is not None,
                )
                for r in self.recipes.values()
            ),
        )

    # Ingredients

    def ingredient(self, id: UUID) -> Ingredient:
        if id not in self.ingredients:
            raise Refused(404, "unknown_ingredient")
        return self.ingredients[id]

    def named(self, name: str) -> Ingredient | None:
        key = catalogue.key(name)
        return next((i for i in self.ingredients.values() if i.key == key), None)

    def add_ingredient(self, name: str) -> Ingredient:
        """It holds what the starter list suggests, and stays to confirm."""
        if existing := self.named(name):
            raise Refused(409, "name_taken", name=existing.name)
        if len(self.ingredients) >= MAX_INGREDIENTS:
            raise Refused(409, "too_many_ingredients", most=MAX_INGREDIENTS)
        ingredient = Ingredient(
            kitchen_id=self.kitchen.id,
            name=name,
            key=catalogue.key(name),
            supplier="",
            contains=list(catalogue.suggest(name).contains),
            traces=[],
        )
        self.session.add(ingredient)
        self.session.flush()
        self.ingredients[ingredient.id] = ingredient
        return ingredient

    def change_ingredient(self, id: UUID, new: IngredientIn) -> None:
        ingredient = self.ingredient(id)
        other = self.named(new.name)
        if other and other is not ingredient:
            raise Refused(409, "name_taken", name=other.name)
        forgotten = catalogue.dropped(new.name, new.contains)
        if new.confirmed and forgotten and not new.acknowledged:
            raise Refused(409, "suggestion_dropped", missing=forgotten)
        before = (
            ingredient.name,
            ingredient.supplier,
            ingredient.contains,
            ingredient.traces,
        )
        after = (new.name, new.supplier, new.contains, new.traces)
        # Nobody could rely on an ingredient that was never confirmed.
        if ingredient.confirmed_at and (before != after or not new.confirmed):
            self.mark(self.book().users(id), new.name)
        ingredient.name = new.name
        ingredient.key = catalogue.key(new.name)
        ingredient.supplier = new.supplier
        ingredient.contains = new.contains
        ingredient.traces = new.traces
        ingredient.confirmed_at = now() if new.confirmed else None

    def delete_ingredient(self, id: UUID) -> None:
        ingredient = self.ingredient(id)
        self.refuse_used(id)
        self.session.delete(ingredient)
        del self.ingredients[id]

    def refuse_used(self, id: UUID) -> None:
        users = [self.recipes[r].name for r, parts in self.parts.items() if id in parts]
        if users:
            raise Refused(409, "used", recipes=sorted(users))

    def mark(self, users: Iterable[UUID], cause: str) -> None:
        """The dishes that someone must look at again, because of what changed."""
        for id in users:
            recipe = self.recipes[id]
            if not recipe.dish:
                continue
            recipe.review_since = recipe.review_since or now()
            causes = [*recipe.review_causes, cause]
            recipe.review_causes = list(dict.fromkeys(causes))[:MAX_CAUSES]

    # Recipes

    def recipe(self, id: UUID) -> Recipe:
        if id not in self.recipes:
            raise Refused(404, "unknown_recipe")
        return self.recipes[id]

    def add_recipe(self, new: NewRecipe) -> Recipe:
        if len(self.recipes) >= MAX_RECIPES:
            raise Refused(409, "too_many_recipes", most=MAX_RECIPES)
        menu = self.menu(new.menu) if new.menu else None
        recipe = Recipe(
            kitchen_id=self.kitchen.id,
            name=new.name,
            dish=new.dish,
            traces=new.traces,
            review_causes=[],
        )
        self.session.add(recipe)
        self.session.flush()
        self.recipes[recipe.id] = recipe
        self.write_parts(recipe, new.parts)
        if menu:
            dish = DishIn(recipe=recipe.id, section=new.section)
            self.write_dishes(menu, [*map(DishIn.model_validate, menu.dishes), dish])
        return recipe

    def change_recipe(self, id: UUID, new: RecipeIn) -> None:
        recipe = self.recipe(id)
        if recipe.dish and not new.dish:
            self.refuse_on_menu(id)
        before = (set(self.parts.get(id, ())), recipe.traces)
        recipe.name = new.name
        recipe.dish = new.dish
        recipe.traces = new.traces
        self.write_parts(recipe, new.parts)
        if (set(self.parts[id]), recipe.traces) != before:
            self.mark(self.book().users(id), recipe.name)

    def write_parts(self, recipe: Recipe, parts: Sequence[PartIn]) -> None:
        ids = list(dict.fromkeys(self.part(part) for part in parts))
        self.parts[recipe.id] = ids
        try:
            self.book().check()
        except CycleError as error:
            # The kitchen had no loop: this recipe closes it, and the path starts there.
            loop = error.names[1:]
            start = loop.index(recipe.name) + 1
            names = [recipe.name, *loop[start:], *loop[:start]]
            raise Refused(409, "cycle", recipes=names) from error
        self.session.execute(delete(Part).where(Part.recipe_id == recipe.id))
        self.session.add_all(
            Part(
                recipe_id=recipe.id,
                position=position,
                kitchen_id=self.kitchen.id,
                ingredient_id=id if id in self.ingredients else None,
                used_id=id if id in self.recipes else None,
            )
            for position, id in enumerate(ids)
        )
        self.session.flush()

    def part(self, part: PartIn) -> UUID:
        if part.ingredient:
            return self.ingredient(part.ingredient).id
        if part.recipe:
            return self.recipe(part.recipe).id
        name = cast(str, part.name)  # A part has one of the three.
        return (self.named(name) or self.add_ingredient(name)).id

    def refuse_on_menu(self, id: UUID) -> None:
        menus = [
            menu.name
            for menu in self.menus.values()
            if any(dish["recipe"] == str(id) for dish in menu.dishes)
        ]
        if menus:
            raise Refused(409, "on_menu", menus=menus)

    def delete_recipe(self, id: UUID) -> None:
        """It leaves the menus too. Their published sheets keep it."""
        recipe = self.recipe(id)
        self.refuse_used(id)
        for menu in self.menus.values():
            menu.dishes = [dish for dish in menu.dishes if dish["recipe"] != str(id)]
        self.session.delete(recipe)
        del self.recipes[id]
        self.parts.pop(id, None)

    def approve_recipe(self, id: UUID, seen: Seen) -> None:
        """Someone looked at the dish after a change. They approve what they saw, not what
        another phone changed in between."""
        recipe = self.recipe(id)
        result = self.book().result(id)
        if not result.complete:
            raise Refused(409, "to_check", names=[*result.unconfirmed, *result.empty])
        if (seen.contains, seen.traces) != (list(result.contains), list(result.traces)):
            raise Refused(409, "changed")
        recipe.review_since = None
        recipe.review_causes = []

    # Menus

    def menu(self, id: UUID) -> Menu:
        if id not in self.menus:
            raise Refused(404, "unknown_menu")
        return self.menus[id]

    def write_dishes(self, menu: Menu, dishes: Iterable[DishIn]) -> None:
        dishes = list(dishes)
        for dish in dishes:
            if not self.recipe(dish.recipe).dish:
                raise Refused(409, "not_a_dish", name=self.recipes[dish.recipe].name)
        if any(count > 1 for count in Counter(d.recipe for d in dishes).values()):
            raise Refused(409, "twice")
        menu.dishes = [dish.model_dump(mode="json") for dish in dishes]

    def new_menu(
        self, name: str, event_date: date | None, source: Menu | None = None
    ) -> Menu:
        """An empty menu, or one with the dishes of another."""
        if len(self.menus) >= MAX_MENUS:
            raise Refused(409, "too_many_menus", most=MAX_MENUS)
        dishes = list(source.dishes) if source else []
        menu = add_menu(self.session, self.kitchen, name, event_date, dishes)
        self.menus[menu.id] = menu
        return menu

    def change_menu(self, id: UUID, new: MenuIn) -> None:
        menu = self.menu(id)
        menu.name = new.name
        menu.event_date = new.event_date
        self.write_dishes(menu, new.dishes)

    def delete_menu(self, id: UUID) -> None:
        self.session.delete(self.menu(id))
        del self.menus[id]

    # Sheets

    def draft(self, menu: Menu, book: Book) -> Content:
        """The sheet of the menu as it would be published now."""
        return {
            "kitchen": self.kitchen.name,
            "menu": menu.name,
            "event_date": menu.event_date.isoformat() if menu.event_date else None,
            "dishes": [
                sheets.draw(
                    book,
                    UUID(dish["recipe"]),
                    dish["section"],
                )
                for dish in menu.dishes
            ],
        }

    def publish(self, id: UUID, digest: str) -> None:
        menu = self.menu(id)
        if not menu.dishes:
            raise Refused(409, "empty_menu")
        book = self.book()
        waiting = [
            book.recipes[UUID(dish["recipe"])].name
            for dish in menu.dishes
            if book.state(UUID(dish["recipe"])) is not State.READY
        ]
        if waiting:
            raise Refused(409, "not_ready", dishes=waiting)
        content = self.draft(menu, book)
        if sheets.digest(content) != digest:
            raise Refused(409, "changed")
        last = last_sheet(self.session, id)
        if last and last.digest == digest:
            return
        number = last.number + 1 if last else 1
        self.session.add(
            Sheet(
                menu_id=id,
                number=number,
                published_at=now(),
                digest=digest,
                content=dict(content),
            )
        )
        self.session.flush()
        self.session.execute(
            delete(Sheet).where(
                Sheet.menu_id == id, Sheet.number <= number - MAX_SHEETS
            )
        )

    def sheet(self, id: UUID, number: int) -> SheetOut:
        """A version, with the date of the one that came after."""
        self.menu(id)
        found = self.session.scalars(
            select(Sheet)
            .where(Sheet.menu_id == id, Sheet.number.in_([number, number + 1]))
            .order_by(Sheet.number)
        ).all()
        if not found or found[0].number != number:
            raise Refused(404, "unknown_sheet")
        return SheetOut(
            number=number,
            published_at=found[0].published_at,
            replaced_at=found[1].published_at if len(found) > 1 else None,
            content=cast(Content, found[0].content),
        )

    # What the page shows

    def whole(self) -> Whole:
        book = self.book()
        history: dict[UUID, list[SheetInfo]] = {id: [] for id in self.menus}
        for menu_id, number, published_at in self.session.execute(
            select(Sheet.menu_id, Sheet.number, Sheet.published_at)
            .where(Sheet.menu_id.in_(self.menus))
            .order_by(Sheet.number.desc())
        ):
            info = SheetInfo(number=number, published_at=published_at)
            history[menu_id].append(info)
        return Whole(
            kitchen=KitchenOut(
                name=self.kitchen.name,
                example=self.kitchen.example,
                expires_on=self.kitchen.expires_on,
            ),
            ingredients=[
                ingredient_out(i)
                for i in sorted(self.ingredients.values(), key=lambda i: i.key)
            ],
            recipes=[
                self.recipe_out(r, book)
                for r in sorted(
                    self.recipes.values(), key=lambda r: catalogue.key(r.name)
                )
            ],
            menus=[self.menu_out(m, book, history[m.id]) for m in self.menus.values()],
        )

    def recipe_out(self, recipe: Recipe, book: Book) -> RecipeOut:
        result = book.result(recipe.id)
        return RecipeOut(
            id=recipe.id,
            name=recipe.name,
            dish=recipe.dish,
            parts=[
                PartOut(
                    ingredient=id if id in self.ingredients else None,
                    recipe=id if id in self.recipes else None,
                )
                for id in self.parts.get(recipe.id, [])
            ],
            own_traces=recipe.traces,
            contains={code: list(names) for code, names in result.contains.items()},
            traces={code: list(names) for code, names in result.traces.items()},
            state=book.state(recipe.id),
            unconfirmed=list(result.unconfirmed),
            empty=list(result.empty),
            review_causes=recipe.review_causes,
        )

    def menu_out(self, menu: Menu, book: Book, history: list[SheetInfo]) -> MenuOut:
        content = self.draft(menu, book)
        digest = sheets.digest(content)
        last = last_sheet(self.session, menu.id) if history else None
        before = cast(Content, last.content)["dishes"] if last else []
        return MenuOut(
            id=menu.id,
            code=menu.code,
            name=menu.name,
            event_date=menu.event_date,
            dishes=[DishIn.model_validate(dish) for dish in menu.dishes],
            digest=digest,
            current=last is not None and last.digest == digest,
            changes=sheets.changes(before, content["dishes"]) if last else [],
            sheets=history,
        )


def ingredient_out(ingredient: Ingredient) -> IngredientOut:
    suggestion = None
    if not ingredient.confirmed_at:
        found = catalogue.suggest(ingredient.name)
        suggestion = SuggestionOut(
            contains=list(found.contains), read_label=found.read_label
        )
    return IngredientOut(
        id=ingredient.id,
        name=ingredient.name,
        supplier=ingredient.supplier,
        contains=ingredient.contains,
        traces=ingredient.traces,
        confirmed_at=ingredient.confirmed_at,
        suggestion=suggestion,
    )


def last_sheet(session: Session, menu: UUID) -> Sheet | None:
    query = select(Sheet).where(Sheet.menu_id == menu)
    return session.scalar(query.order_by(Sheet.number.desc()).limit(1))


def public_sheet(session: Session, code: str) -> PublicSheet:
    """The last sheet of a menu, with what the kitchen changed since."""
    freeze(session)
    menu = session.scalar(select(Menu).where(Menu.code == code))
    kitchen = session.get(Kitchen, menu.kitchen_id) if menu else None
    sheet = last_sheet(session, menu.id) if menu else None
    if not kitchen or not sheet:
        raise Refused(404, "unknown_sheet")
    content = cast(Content, sheet.content)
    book = Pantry.of(session, kitchen).book()
    event_date = content["event_date"]
    return PublicSheet(
        number=sheet.number,
        published_at=sheet.published_at,
        kitchen=content["kitchen"],
        menu=content["menu"],
        event_date=date.fromisoformat(event_date) if event_date else None,
        example=kitchen.example,
        dishes=[sheets.public_dish(dish, book) for dish in content["dishes"]],
    )


def open_kitchen(session: Session, secret: str) -> Pantry:
    """To read it. Notes that someone opened it today: it is kept that much longer."""
    today = func.current_date()
    session.execute(
        update(Kitchen)
        .where(Kitchen.secret_hash == hashed(secret), Kitchen.opened_on != today)
        .values(opened_on=today)
    )
    session.commit()
    freeze(session)
    return Pantry.of(session, find_kitchen(session, secret, lock=False))
