# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Quatorze: the ingredients, the recipes, the menus and the published sheets of a kitchen."""

from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    ColumnElement,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    LargeBinary,
    String,
    UniqueConstraint,
    and_,
    func,
    or_,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vps_bdd.base import Base

NAME = 120
# A kitchen that nobody opens is deleted: a sheet that nobody looks after is a danger. It is
# more than a year, for the stall of a yearly event.
KEPT = timedelta(days=400)
EXAMPLE_KEPT = timedelta(days=7)


class Kitchen(Base):
    """secret_hash: the SHA-256 of the secret of its link, which is never stored.
    opened_on: the last day that someone opened it with this link."""

    __tablename__ = "quatorze_kitchen"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    secret_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    name: Mapped[str] = mapped_column(String(NAME))
    example: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    opened_on: Mapped[date] = mapped_column(
        server_default=func.current_date(), index=True
    )

    @property
    def expires_on(self) -> date:
        return self.opened_on + (EXAMPLE_KEPT if self.example else KEPT)

    @classmethod
    def expired(cls, today: date) -> ColumnElement[bool]:
        """The kitchens to delete."""
        return or_(
            cls.opened_on < today - KEPT,
            and_(cls.example, cls.opened_on < today - EXAMPLE_KEPT),
        )


class Ingredient(Base):
    """key: its name without case nor accents, once in a kitchen.
    confirmed_at: when someone read its label. Without it, contains and traces are only
    suggestions."""

    __tablename__ = "quatorze_ingredient"
    __table_args__ = (
        UniqueConstraint("kitchen_id", "key"),
        # What a part refers to, so that it stays in its kitchen.
        UniqueConstraint("kitchen_id", "id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kitchen_id: Mapped[UUID] = mapped_column(
        ForeignKey("quatorze_kitchen.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(NAME))
    key: Mapped[str] = mapped_column(String(2 * NAME))
    supplier: Mapped[str] = mapped_column(String(NAME), default="")
    contains: Mapped[list[str]] = mapped_column(ARRAY(String(40)))
    traces: Mapped[list[str]] = mapped_column(ARRAY(String(40)))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Recipe(Base):
    """A dish of the menu, or a base (a sauce, a dough) that other recipes use.

    review_since and review_causes: what it uses changed, and nobody looked at it since.
    """

    __tablename__ = "quatorze_recipe"
    __table_args__ = (UniqueConstraint("kitchen_id", "id"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kitchen_id: Mapped[UUID] = mapped_column(
        ForeignKey("quatorze_kitchen.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(NAME))
    dish: Mapped[bool]
    traces: Mapped[list[str]] = mapped_column(ARRAY(String(40)))
    review_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_causes: Mapped[list[str]] = mapped_column(ARRAY(String(NAME)))


class Part(Base):
    """What a recipe uses: an ingredient or another recipe, of the same kitchen. The
    database refuses to delete one that is used."""

    __tablename__ = "quatorze_part"
    __table_args__ = (
        CheckConstraint("num_nonnulls(ingredient_id, used_id) = 1", name="one_thing"),
        CheckConstraint("used_id <> recipe_id", name="not_itself"),
        ForeignKeyConstraint(
            ["kitchen_id", "recipe_id"],
            ["quatorze_recipe.kitchen_id", "quatorze_recipe.id"],
            name="fk_quatorze_part_recipe",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["kitchen_id", "ingredient_id"],
            ["quatorze_ingredient.kitchen_id", "quatorze_ingredient.id"],
            name="fk_quatorze_part_ingredient",
        ),
        ForeignKeyConstraint(
            ["kitchen_id", "used_id"],
            ["quatorze_recipe.kitchen_id", "quatorze_recipe.id"],
            name="fk_quatorze_part_used",
        ),
    )

    recipe_id: Mapped[UUID] = mapped_column(primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    # Without it, a kitchen would lose its ingredients before the parts that use them.
    kitchen_id: Mapped[UUID] = mapped_column(
        ForeignKey("quatorze_kitchen.id", ondelete="CASCADE"), index=True
    )
    ingredient_id: Mapped[UUID | None]
    used_id: Mapped[UUID | None]


class Menu(Base):
    """code: the address of its public page. dishes: [{"recipe": id, "section": name}]."""

    __tablename__ = "quatorze_menu"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kitchen_id: Mapped[UUID] = mapped_column(
        ForeignKey("quatorze_kitchen.id", ondelete="CASCADE"), index=True
    )
    code: Mapped[str] = mapped_column(String(22), unique=True)
    name: Mapped[str] = mapped_column(String(NAME))
    event_date: Mapped[date | None]
    dishes: Mapped[list[dict[str, str]]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Sheet(Base):
    """A version of the sheet of a menu, that nothing changes once it is published."""

    __tablename__ = "quatorze_sheet"

    menu_id: Mapped[UUID] = mapped_column(
        ForeignKey("quatorze_menu.id", ondelete="CASCADE"), primary_key=True
    )
    number: Mapped[int] = mapped_column(primary_key=True)
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    digest: Mapped[str] = mapped_column(String(64))
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)
