# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""add the tables of the inference."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "de1ef89f8eb0"
down_revision: str | Sequence[str] | None = "9c3de47c400a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "inference_space",
        sa.Column("name", sa.String(length=40), nullable=False),
        sa.Column("state", sa.String(length=10), nullable=False),
        sa.Column("state_since", sa.DateTime(timezone=True), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_by", sa.Uuid(), nullable=True),
        sa.Column("woken_by", sa.Uuid(), nullable=True),
        sa.Column("retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("detail", sa.String(length=200), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("start_seconds", sa.Integer(), nullable=True),
        sa.Column("keeper", sa.String(length=40), nullable=False),
        sa.Column("keeper_until", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "state IN ('stopped', 'starting', 'ready', 'draining', 'stopping')",
            name=op.f("ck_inference_space_state"),
        ),
        sa.PrimaryKeyConstraint("name", name=op.f("pk_inference_space")),
    )
    op.create_table(
        "inference_allowance",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("used", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("used >= 0", name=op.f("ck_inference_allowance_used")),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["chevetre_account.id"],
            name=op.f("fk_inference_allowance_account_id_chevetre_account"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "owner_id", "starts_at", name=op.f("pk_inference_allowance")
        ),
    )
    op.create_index(
        op.f("ix_inference_allowance_account_id"),
        "inference_allowance",
        ["account_id"],
        unique=False,
    )
    op.create_table(
        "inference_calls",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("minute", sa.DateTime(timezone=True), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["chevetre_account.id"],
            name=op.f("fk_inference_calls_account_id_chevetre_account"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "account_id", "minute", name=op.f("pk_inference_calls")
        ),
    )
    op.create_table(
        "inference_key",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("hint", sa.String(length=4), nullable=False),
        sa.Column("monthly_limit", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_on", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["chevetre_account.id"],
            name=op.f("fk_inference_key_account_id_chevetre_account"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inference_key")),
        sa.UniqueConstraint("key_hash", name=op.f("uq_inference_key_key_hash")),
    )
    op.create_index(
        op.f("ix_inference_key_account_id"),
        "inference_key",
        ["account_id"],
        unique=False,
    )
    op.create_table(
        "inference_spending",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("space_name", sa.String(length=40), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("micros", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("micros >= 0", name=op.f("ck_inference_spending_micros")),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["chevetre_account.id"],
            name=op.f("fk_inference_spending_account_id_chevetre_account"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inference_spending")),
    )
    op.create_index(
        op.f("ix_inference_spending_account_id"),
        "inference_spending",
        ["account_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_inference_spending_run_id"),
        "inference_spending",
        ["run_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_inference_spending_starts_at"),
        "inference_spending",
        ["starts_at"],
        unique=False,
    )
    op.create_table(
        "inference_ticket",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("space_name", sa.String(length=40), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("beat_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["space_name"],
            ["inference_space.name"],
            name=op.f("fk_inference_ticket_space_name_inference_space"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inference_ticket")),
    )
    op.create_index(
        op.f("ix_inference_ticket_space_name_created_at"),
        "inference_ticket",
        ["space_name", "created_at"],
        unique=False,
    )
    op.create_table(
        "inference_job",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("key_id", sa.Uuid(), nullable=True),
        sa.Column("operation", sa.String(length=20), nullable=False),
        sa.Column("options", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("state", sa.String(length=10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("runner", sa.String(length=40), nullable=False),
        sa.Column("runner_until", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "state IN ('open', 'queued', 'done', 'cancelled')",
            name=op.f("ck_inference_job_state"),
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["chevetre_account.id"],
            name=op.f("fk_inference_job_account_id_chevetre_account"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["key_id"],
            ["inference_key.id"],
            name=op.f("fk_inference_job_key_id_inference_key"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inference_job")),
    )
    op.create_index(
        op.f("ix_inference_job_account_id"),
        "inference_job",
        ["account_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_inference_job_expires_at"),
        "inference_job",
        ["expires_at"],
        unique=False,
    )
    op.create_table(
        "inference_usage",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("key_id", sa.Uuid(), nullable=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("model", sa.String(length=60), nullable=False),
        sa.Column("state", sa.String(length=10), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("waited_ms", sa.Integer(), nullable=False),
        sa.Column("took_ms", sa.Integer(), nullable=False),
        sa.Column("error", sa.String(length=40), nullable=False),
        sa.CheckConstraint(
            "state IN ('reserved', 'done', 'failed', 'cut')",
            name=op.f("ck_inference_usage_state"),
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["chevetre_account.id"],
            name=op.f("fk_inference_usage_account_id_chevetre_account"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["key_id"],
            ["inference_key.id"],
            name=op.f("fk_inference_usage_key_id_inference_key"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inference_usage")),
    )
    op.create_index(
        op.f("ix_inference_usage_account_id_created_at"),
        "inference_usage",
        ["account_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "inference_job_picture",
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=10), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=True),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("media_type", sa.String(length=20), nullable=False),
        sa.Column("light", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("report", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error", sa.String(length=40), nullable=False),
        sa.CheckConstraint(
            "state IN ('waiting', 'done', 'failed')",
            name=op.f("ck_inference_job_picture_state"),
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["inference_job.id"],
            name=op.f("fk_inference_job_picture_job_id_inference_job"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "job_id", "position", name=op.f("pk_inference_job_picture")
        ),
    )
    op.create_table(
        "inference_strike",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(length=40), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["chevetre_account.id"],
            name=op.f("fk_inference_strike_account_id_chevetre_account"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inference_strike")),
    )
    op.create_index(
        op.f("ix_inference_strike_account_id_created_at"),
        "inference_strike",
        ["account_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "inference_suspension",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(length=40), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["chevetre_account.id"],
            name=op.f("fk_inference_suspension_account_id_chevetre_account"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("account_id", name=op.f("pk_inference_suspension")),
    )
    op.create_table(
        "inference_note",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("text", sa.String(length=1000), nullable=False),
        sa.Column("contact", sa.String(length=254), nullable=False),
        sa.CheckConstraint(
            "kind IN ('report', 'wish')", name=op.f("ck_inference_note_kind")
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["chevetre_account.id"],
            name=op.f("fk_inference_note_account_id_chevetre_account"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inference_note")),
    )
    op.create_index(
        op.f("ix_inference_note_account_id"),
        "inference_note",
        ["account_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_inference_note_created_at"),
        "inference_note",
        ["created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_inference_note_created_at"), table_name="inference_note")
    op.drop_index(op.f("ix_inference_note_account_id"), table_name="inference_note")
    op.drop_table("inference_note")
    op.drop_table("inference_suspension")
    op.drop_index(
        op.f("ix_inference_strike_account_id_created_at"), table_name="inference_strike"
    )
    op.drop_table("inference_strike")
    op.drop_table("inference_job_picture")
    op.drop_index(
        op.f("ix_inference_usage_account_id_created_at"), table_name="inference_usage"
    )
    op.drop_table("inference_usage")
    op.drop_index(op.f("ix_inference_job_expires_at"), table_name="inference_job")
    op.drop_index(op.f("ix_inference_job_account_id"), table_name="inference_job")
    op.drop_table("inference_job")
    op.drop_index(
        op.f("ix_inference_ticket_space_name_created_at"), table_name="inference_ticket"
    )
    op.drop_table("inference_ticket")
    op.drop_index(
        op.f("ix_inference_spending_starts_at"), table_name="inference_spending"
    )
    op.drop_index(op.f("ix_inference_spending_run_id"), table_name="inference_spending")
    op.drop_index(
        op.f("ix_inference_spending_account_id"), table_name="inference_spending"
    )
    op.drop_table("inference_spending")
    op.drop_index(op.f("ix_inference_key_account_id"), table_name="inference_key")
    op.drop_table("inference_key")
    op.drop_table("inference_calls")
    op.drop_index(
        op.f("ix_inference_allowance_account_id"), table_name="inference_allowance"
    )
    op.drop_table("inference_allowance")
    op.drop_table("inference_space")
