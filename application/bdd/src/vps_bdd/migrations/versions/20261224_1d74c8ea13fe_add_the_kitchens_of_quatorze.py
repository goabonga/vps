# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""add the kitchens of quatorze."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "1d74c8ea13fe"
down_revision: str | Sequence[str] | None = "2923bcc7d720"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "quatorze_kitchen",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("secret_hash", sa.LargeBinary(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("example", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "opened_on",
            sa.Date(),
            server_default=sa.text("CURRENT_DATE"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quatorze_kitchen")),
        sa.UniqueConstraint(
            "secret_hash", name=op.f("uq_quatorze_kitchen_secret_hash")
        ),
    )
    op.create_index(
        op.f("ix_quatorze_kitchen_opened_on"),
        "quatorze_kitchen",
        ["opened_on"],
        unique=False,
    )
    op.create_table(
        "quatorze_ingredient",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kitchen_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("key", sa.String(length=240), nullable=False),
        sa.Column("supplier", sa.String(length=120), nullable=False),
        sa.Column("contains", postgresql.ARRAY(sa.String(length=40)), nullable=False),
        sa.Column("traces", postgresql.ARRAY(sa.String(length=40)), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["kitchen_id"],
            ["quatorze_kitchen.id"],
            name=op.f("fk_quatorze_ingredient_kitchen_id_quatorze_kitchen"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quatorze_ingredient")),
        sa.UniqueConstraint(
            "kitchen_id", "id", name=op.f("uq_quatorze_ingredient_kitchen_id_id")
        ),
        sa.UniqueConstraint(
            "kitchen_id", "key", name=op.f("uq_quatorze_ingredient_kitchen_id_key")
        ),
    )
    op.create_table(
        "quatorze_menu",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kitchen_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=22), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("event_date", sa.Date(), nullable=True),
        sa.Column("dishes", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["kitchen_id"],
            ["quatorze_kitchen.id"],
            name=op.f("fk_quatorze_menu_kitchen_id_quatorze_kitchen"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quatorze_menu")),
        sa.UniqueConstraint("code", name=op.f("uq_quatorze_menu_code")),
    )
    op.create_index(
        op.f("ix_quatorze_menu_kitchen_id"),
        "quatorze_menu",
        ["kitchen_id"],
        unique=False,
    )
    op.create_table(
        "quatorze_recipe",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kitchen_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("dish", sa.Boolean(), nullable=False),
        sa.Column("traces", postgresql.ARRAY(sa.String(length=40)), nullable=False),
        sa.Column("review_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "review_causes", postgresql.ARRAY(sa.String(length=120)), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["kitchen_id"],
            ["quatorze_kitchen.id"],
            name=op.f("fk_quatorze_recipe_kitchen_id_quatorze_kitchen"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_quatorze_recipe")),
        sa.UniqueConstraint(
            "kitchen_id", "id", name=op.f("uq_quatorze_recipe_kitchen_id_id")
        ),
    )
    op.create_table(
        "quatorze_part",
        sa.Column("recipe_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kitchen_id", sa.Uuid(), nullable=False),
        sa.Column("ingredient_id", sa.Uuid(), nullable=True),
        sa.Column("used_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "num_nonnulls(ingredient_id, used_id) = 1",
            name=op.f("ck_quatorze_part_one_thing"),
        ),
        sa.CheckConstraint(
            "used_id <> recipe_id", name=op.f("ck_quatorze_part_not_itself")
        ),
        sa.ForeignKeyConstraint(
            ["kitchen_id", "ingredient_id"],
            ["quatorze_ingredient.kitchen_id", "quatorze_ingredient.id"],
            name="fk_quatorze_part_ingredient",
        ),
        sa.ForeignKeyConstraint(
            ["kitchen_id", "recipe_id"],
            ["quatorze_recipe.kitchen_id", "quatorze_recipe.id"],
            name="fk_quatorze_part_recipe",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["kitchen_id", "used_id"],
            ["quatorze_recipe.kitchen_id", "quatorze_recipe.id"],
            name="fk_quatorze_part_used",
        ),
        sa.ForeignKeyConstraint(
            ["kitchen_id"],
            ["quatorze_kitchen.id"],
            name=op.f("fk_quatorze_part_kitchen_id_quatorze_kitchen"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("recipe_id", "position", name=op.f("pk_quatorze_part")),
    )
    op.create_index(
        op.f("ix_quatorze_part_kitchen_id"),
        "quatorze_part",
        ["kitchen_id"],
        unique=False,
    )
    op.create_table(
        "quatorze_sheet",
        sa.Column("menu_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column(
            "published_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("digest", sa.String(length=64), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(
            ["menu_id"],
            ["quatorze_menu.id"],
            name=op.f("fk_quatorze_sheet_menu_id_quatorze_menu"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("menu_id", "number", name=op.f("pk_quatorze_sheet")),
    )


def downgrade() -> None:
    op.drop_table("quatorze_sheet")
    op.drop_index(op.f("ix_quatorze_part_kitchen_id"), table_name="quatorze_part")
    op.drop_table("quatorze_part")
    op.drop_table("quatorze_recipe")
    op.drop_index(op.f("ix_quatorze_menu_kitchen_id"), table_name="quatorze_menu")
    op.drop_table("quatorze_menu")
    op.drop_table("quatorze_ingredient")
    op.drop_index(op.f("ix_quatorze_kitchen_opened_on"), table_name="quatorze_kitchen")
    op.drop_table("quatorze_kitchen")
