# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""add the register of the tags."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "708f43760990"
down_revision: str | Sequence[str] | None = "2923bcc7d720"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The tables of the log, whose rows are only added.
LOG = ("greffier_entry", "greffier_node", "greffier_head")


def upgrade() -> None:
    op.create_table(
        "greffier_action",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=140), nullable=False),
        sa.Column("followed", sa.Boolean(), nullable=False),
        sa.Column("last_read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure", sa.String(length=100), server_default="", nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_greffier_action")),
        sa.UniqueConstraint("name", name=op.f("uq_greffier_action_name")),
    )
    op.create_table(
        "greffier_head",
        sa.Column("size", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("key", sa.String(length=300), nullable=False),
        sa.Column("temporary", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("size", name=op.f("pk_greffier_head")),
    )
    op.create_table(
        "greffier_node",
        sa.Column("level", sa.SmallInteger(), nullable=False),
        sa.Column("position", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("hash", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint("level", "position", name=op.f("pk_greffier_node")),
    )
    op.create_table(
        "greffier_entry",
        sa.Column("position", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("hash", sa.LargeBinary(), nullable=False),
        sa.Column("event", sa.String(length=10), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("action_id", sa.Integer(), nullable=True),
        sa.Column("tag", sa.String(length=250), nullable=True),
        sa.Column("before", sa.String(length=64), nullable=True),
        sa.Column("after", sa.String(length=64), nullable=True),
        sa.Column("previous_read_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["action_id"],
            ["greffier_action.id"],
            name=op.f("fk_greffier_entry_action_id_greffier_action"),
        ),
        sa.PrimaryKeyConstraint("position", name=op.f("pk_greffier_entry")),
    )
    op.create_index(
        op.f("ix_greffier_entry_action_id_tag_position"),
        "greffier_entry",
        ["action_id", "tag", "position"],
        unique=False,
    )
    op.create_index(
        "ix_greffier_entry_movement",
        "greffier_entry",
        ["position"],
        unique=False,
        postgresql_where=sa.text("event IN ('moved', 'deleted', 'returned')"),
    )
    op.create_index(
        "ix_greffier_entry_round",
        "greffier_entry",
        ["at"],
        unique=False,
        postgresql_where=sa.text("event = 'round'"),
    )
    op.create_table(
        "greffier_tag",
        sa.Column("action_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=250), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("commit", sa.String(length=64), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("position", sa.BigInteger(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("movements", sa.Integer(), server_default="0", nullable=False),
        sa.ForeignKeyConstraint(
            ["action_id"],
            ["greffier_action.id"],
            name=op.f("fk_greffier_tag_action_id_greffier_action"),
        ),
        sa.PrimaryKeyConstraint("action_id", "name", name=op.f("pk_greffier_tag")),
    )
    op.execute("""
        CREATE FUNCTION greffier_refuse() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'the rows of % are never changed nor deleted', TG_TABLE_NAME;
        END $$
    """)
    for table in LOG:
        op.execute(f"""
            CREATE TRIGGER {table}_append_only
            BEFORE UPDATE OR DELETE OR TRUNCATE ON {table}
            FOR EACH STATEMENT EXECUTE FUNCTION greffier_refuse()
        """)


def downgrade() -> None:
    op.drop_table("greffier_tag")
    op.drop_index(
        "ix_greffier_entry_round",
        table_name="greffier_entry",
        postgresql_where=sa.text("event = 'round'"),
    )
    op.drop_index(
        "ix_greffier_entry_movement",
        table_name="greffier_entry",
        postgresql_where=sa.text("event IN ('moved', 'deleted', 'returned')"),
    )
    op.drop_index(
        op.f("ix_greffier_entry_action_id_tag_position"), table_name="greffier_entry"
    )
    op.drop_table("greffier_entry")
    op.drop_table("greffier_node")
    op.drop_table("greffier_head")
    op.drop_table("greffier_action")
    op.execute("DROP FUNCTION greffier_refuse()")
