# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""waiting email."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7d41c06be92a"
down_revision: str | Sequence[str] | None = "ce2de329c362"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The emails that wait then are not sent.
loses = ["table waiting_email"]


def upgrade() -> None:
    op.create_table(
        "waiting_email",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("asked", sa.Boolean(), nullable=False),
        sa.Column("sealed", sa.LargeBinary(), nullable=False),
        sa.Column("written_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("tries", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("next_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("why", sa.String(length=60), nullable=True),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["account.id"],
            name=op.f("fk_waiting_email_account_id_account"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_waiting_email")),
    )
    op.create_index(
        op.f("ix_waiting_email_account_id"),
        "waiting_email",
        ["account_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_waiting_email_next_at"), "waiting_email", ["next_at"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_waiting_email_next_at"), table_name="waiting_email")
    op.drop_index(op.f("ix_waiting_email_account_id"), table_name="waiting_email")
    op.drop_table("waiting_email")
