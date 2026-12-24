# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""add the tables of chevetre."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "315428d50ccc"
down_revision: str | Sequence[str] | None = "2923bcc7d720"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chevetre_account",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("stripe_customer_id", sa.String(length=255), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chevetre_account")),
        sa.UniqueConstraint("email", name=op.f("uq_chevetre_account_email")),
        sa.UniqueConstraint(
            "stripe_customer_id", name=op.f("uq_chevetre_account_stripe_customer_id")
        ),
    )
    op.create_index(
        op.f("ix_chevetre_account_seen_at"),
        "chevetre_account",
        ["seen_at"],
        unique=False,
    )
    op.create_table(
        "chevetre_event",
        sa.Column("id", sa.String(length=255), nullable=False),
        sa.Column("type", sa.String(length=100), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chevetre_event")),
    )
    op.create_index(
        op.f("ix_chevetre_event_received_at"),
        "chevetre_event",
        ["received_at"],
        unique=False,
    )
    op.create_table(
        "chevetre_link",
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("token_hash", name=op.f("pk_chevetre_link")),
    )
    op.create_index(
        op.f("ix_chevetre_link_created_at"),
        "chevetre_link",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_chevetre_link_email"), "chevetre_link", ["email"], unique=False
    )
    op.create_table(
        "chevetre_solution",
        sa.Column("slug", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=80), nullable=False),
        sa.Column("summary", sa.String(length=400), nullable=False),
        sa.Column("free", sa.Boolean(), nullable=False),
        sa.Column("license", sa.String(length=80), nullable=False),
        sa.Column("contents", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("requirements", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.PrimaryKeyConstraint("slug", name=op.f("pk_chevetre_solution")),
    )
    op.create_table(
        "chevetre_order",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period", sa.String(length=5), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("terms_version", sa.String(length=40), nullable=False),
        sa.Column("as_business", sa.Boolean(), nullable=False),
        sa.Column("stripe_session_id", sa.String(length=255), nullable=True),
        sa.Column("stripe_subscription_id", sa.String(length=255), nullable=True),
        sa.Column("delivery_asked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "period IN ('month', 'year')", name=op.f("ck_chevetre_order_period")
        ),
        sa.CheckConstraint("amount > 0", name=op.f("ck_chevetre_order_amount")),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["chevetre_account.id"],
            name=op.f("fk_chevetre_order_account_id_chevetre_account"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chevetre_order")),
        sa.UniqueConstraint(
            "stripe_subscription_id",
            name=op.f("uq_chevetre_order_stripe_subscription_id"),
        ),
    )
    op.create_index(
        op.f("ix_chevetre_order_account_id"),
        "chevetre_order",
        ["account_id"],
        unique=False,
    )
    op.create_table(
        "chevetre_session",
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["chevetre_account.id"],
            name=op.f("fk_chevetre_session_account_id_chevetre_account"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("token_hash", name=op.f("pk_chevetre_session")),
    )
    op.create_index(
        op.f("ix_chevetre_session_account_id"),
        "chevetre_session",
        ["account_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_chevetre_session_expires_at"),
        "chevetre_session",
        ["expires_at"],
        unique=False,
    )
    op.create_table(
        "chevetre_subscription",
        sa.Column("id", sa.String(length=255), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("period", sa.String(length=5), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("unpaid_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("blocked", sa.String(length=10), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["chevetre_account.id"],
            name=op.f("fk_chevetre_subscription_account_id_chevetre_account"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chevetre_subscription")),
    )
    op.create_index(
        op.f("ix_chevetre_subscription_account_id"),
        "chevetre_subscription",
        ["account_id"],
        unique=False,
    )
    op.create_table(
        "chevetre_token",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_on", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["chevetre_account.id"],
            name=op.f("fk_chevetre_token_account_id_chevetre_account"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chevetre_token")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_chevetre_token_token_hash")),
    )
    op.create_index(
        op.f("ix_chevetre_token_account_id"),
        "chevetre_token",
        ["account_id"],
        unique=False,
    )
    op.create_table(
        "chevetre_version",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("solution_slug", sa.String(length=40), nullable=False),
        sa.Column("major", sa.Integer(), nullable=False),
        sa.Column("minor", sa.Integer(), nullable=False),
        sa.Column("patch", sa.Integer(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("changelog", sa.Text(), nullable=False),
        sa.Column("docs", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("files", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("signature", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["solution_slug"],
            ["chevetre_solution.slug"],
            name=op.f("fk_chevetre_version_solution_slug_chevetre_solution"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chevetre_version")),
        sa.UniqueConstraint(
            "solution_slug",
            "major",
            "minor",
            "patch",
            name=op.f("uq_chevetre_version_solution_slug_major_minor_patch"),
        ),
    )
    op.create_table(
        "chevetre_download",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("via", sa.String(length=5), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["chevetre_account.id"],
            name=op.f("fk_chevetre_download_account_id_chevetre_account"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["chevetre_version.id"],
            name=op.f("fk_chevetre_download_version_id_chevetre_version"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chevetre_download")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_chevetre_download_token_hash")),
    )
    op.create_index(
        op.f("ix_chevetre_download_account_id_delivered_at"),
        "chevetre_download",
        ["account_id", "delivered_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_chevetre_download_account_id_delivered_at"),
        table_name="chevetre_download",
    )
    op.drop_table("chevetre_download")
    op.drop_table("chevetre_version")
    op.drop_index(op.f("ix_chevetre_token_account_id"), table_name="chevetre_token")
    op.drop_table("chevetre_token")
    op.drop_index(
        op.f("ix_chevetre_subscription_account_id"), table_name="chevetre_subscription"
    )
    op.drop_table("chevetre_subscription")
    op.drop_index(op.f("ix_chevetre_session_expires_at"), table_name="chevetre_session")
    op.drop_index(op.f("ix_chevetre_session_account_id"), table_name="chevetre_session")
    op.drop_table("chevetre_session")
    op.drop_index(op.f("ix_chevetre_order_account_id"), table_name="chevetre_order")
    op.drop_table("chevetre_order")
    op.drop_table("chevetre_solution")
    op.drop_index(op.f("ix_chevetre_link_email"), table_name="chevetre_link")
    op.drop_index(op.f("ix_chevetre_link_created_at"), table_name="chevetre_link")
    op.drop_table("chevetre_link")
    op.drop_index(op.f("ix_chevetre_event_received_at"), table_name="chevetre_event")
    op.drop_table("chevetre_event")
    op.drop_index(op.f("ix_chevetre_account_seen_at"), table_name="chevetre_account")
    op.drop_table("chevetre_account")
