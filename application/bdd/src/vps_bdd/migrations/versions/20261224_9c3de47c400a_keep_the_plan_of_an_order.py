# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""keep the plan of an order."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9c3de47c400a"
down_revision: str | Sequence[str] | None = "315428d50ccc"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "chevetre_order",
        sa.Column("plan", sa.String(length=40), server_default="", nullable=False),
    )
    op.add_column(
        "chevetre_subscription",
        sa.Column("price_id", sa.String(length=255), server_default="", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("chevetre_subscription", "price_id")
    op.drop_column("chevetre_order", "plan")
