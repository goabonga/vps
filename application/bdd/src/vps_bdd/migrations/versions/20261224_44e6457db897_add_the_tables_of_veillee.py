# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""add the tables of veillee."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "44e6457db897"
down_revision: str | Sequence[str] | None = "2923bcc7d720"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:

    op.create_table(
        "veillee_notice",
        sa.Column("id", sa.String(length=16), nullable=False),
        sa.Column("published", sa.Date(), nullable=False),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("buyer", sa.Text(), nullable=False),
        sa.Column("departments", postgresql.ARRAY(sa.String(length=3)), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "corrections",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column("closed_by", sa.String(length=16), nullable=True),
        sa.Column(
            "read_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_veillee_notice")),
    )
    op.create_index(
        op.f("ix_veillee_notice_deadline"), "veillee_notice", ["deadline"], unique=False
    )
    op.create_index(
        "ix_veillee_notice_departments",
        "veillee_notice",
        ["departments"],
        unique=False,
        postgresql_using="gin",
    )
    op.create_table(
        "veillee_reading",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("tried_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("read_until", sa.Date(), nullable=True),
        sa.Column("problem", sa.Text(), server_default="", nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_veillee_reading_alone")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_veillee_reading")),
    )
    op.create_table(
        "veillee_space",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("key_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("profile", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "new_since",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_veillee_space")),
        sa.UniqueConstraint("key_hash", name=op.f("uq_veillee_space_key_hash")),
    )
    op.create_index(
        op.f("ix_veillee_space_seen_at"), "veillee_space", ["seen_at"], unique=False
    )
    op.create_table(
        "veillee_choice",
        sa.Column("space_id", sa.Integer(), nullable=False),
        sa.Column("notice_id", sa.String(length=16), nullable=False),
        sa.Column("choice", sa.String(length=4), nullable=False),
        sa.Column(
            "chosen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "choice IN ('go', 'no')", name=op.f("ck_veillee_choice_known")
        ),
        sa.ForeignKeyConstraint(
            ["space_id"],
            ["veillee_space.id"],
            name=op.f("fk_veillee_choice_space_id_veillee_space"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "space_id", "notice_id", name=op.f("pk_veillee_choice")
        ),
    )


def downgrade() -> None:

    op.drop_table("veillee_choice")
    op.drop_index(op.f("ix_veillee_space_seen_at"), table_name="veillee_space")
    op.drop_table("veillee_space")
    op.drop_table("veillee_reading")
    op.drop_index(
        "ix_veillee_notice_departments",
        table_name="veillee_notice",
        postgresql_using="gin",
    )
    op.drop_index(op.f("ix_veillee_notice_deadline"), table_name="veillee_notice")
    op.drop_table("veillee_notice")
