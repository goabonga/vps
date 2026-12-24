# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""add the saved stacks and the releases."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "2f71e6a7e2fa"
down_revision: str | Sequence[str] | None = "2923bcc7d720"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "escales_feed",
        sa.Column("application", sa.String(length=60), nullable=False),
        sa.Column("latest", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("etag", sa.String(length=200), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("application", name=op.f("pk_escales_feed")),
    )
    op.create_table(
        "escales_stack",
        sa.Column("secret_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("services", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("done", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "used_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("secret_hash", name=op.f("pk_escales_stack")),
    )
    op.create_index(
        op.f("ix_escales_stack_used_at"), "escales_stack", ["used_at"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_escales_stack_used_at"), table_name="escales_stack")
    op.drop_table("escales_stack")
    op.drop_table("escales_feed")
