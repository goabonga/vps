# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""add the tables of decalage.

The colours of the Tempo days, and the summaries that a secret link opens.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "6bea6c760056"
down_revision: str | Sequence[str] | None = "2923bcc7d720"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "decalage_summary",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("secret_hash", sa.LargeBinary(), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_on", sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decalage_summary")),
        sa.UniqueConstraint(
            "secret_hash", name=op.f("uq_decalage_summary_secret_hash")
        ),
    )
    op.create_index(
        op.f("ix_decalage_summary_expires_on"),
        "decalage_summary",
        ["expires_on"],
        unique=False,
    )
    op.create_table(
        "decalage_tempo_day",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("colour", sa.String(length=5), nullable=False),
        sa.CheckConstraint(
            "colour IN ('blue', 'white', 'red')",
            name=op.f("ck_decalage_tempo_day_colour"),
        ),
        sa.PrimaryKeyConstraint("day", name=op.f("pk_decalage_tempo_day")),
    )


def downgrade() -> None:
    op.drop_table("decalage_tempo_day")
    op.drop_index(op.f("ix_decalage_summary_expires_on"), table_name="decalage_summary")
    op.drop_table("decalage_summary")
