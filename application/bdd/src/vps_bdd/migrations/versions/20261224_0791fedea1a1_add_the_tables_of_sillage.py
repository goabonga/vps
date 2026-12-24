# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""add the tables of sillage."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0791fedea1a1"
down_revision: str | Sequence[str] | None = "2923bcc7d720"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sillage_advisory",
        sa.Column("id", sa.String(length=100), nullable=False),
        sa.Column("aliases", postgresql.ARRAY(sa.String(length=100)), nullable=False),
        sa.Column("source", sa.String(length=80), nullable=False),
        sa.Column("licence", sa.String(length=40), nullable=False),
        sa.Column("summary", sa.String(length=300), nullable=False),
        sa.Column("severity", sa.String(length=10), nullable=False),
        sa.Column("severity_origin", sa.String(length=10), nullable=False),
        sa.Column("score", sa.Double(), nullable=True),
        sa.Column("vector", sa.String(length=200), nullable=False),
        sa.Column("published", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modified", sa.String(length=40), nullable=False),
        sa.Column("fixed", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("previous_severity", sa.String(length=10), nullable=True),
        sa.Column("severity_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sillage_advisory")),
    )
    op.create_table(
        "sillage_component",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), nullable=False),
        sa.Column("purl", sa.String(length=1600), nullable=False),
        sa.Column("ecosystem", sa.String(length=20), nullable=False),
        sa.Column("package", sa.String(length=512), nullable=False),
        sa.Column("version", sa.String(length=512), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "refused", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sillage_component")),
        sa.UniqueConstraint("purl", name=op.f("uq_sillage_component_purl")),
    )
    op.create_index(
        op.f("ix_sillage_component_checked_at"),
        "sillage_component",
        ["checked_at"],
        unique=False,
    )
    op.create_table(
        "sillage_run",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("components", sa.Integer(), nullable=False),
        sa.Column("requests", sa.Integer(), nullable=False),
        sa.Column("error", sa.String(length=200), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sillage_run")),
    )
    op.create_index(
        op.f("ix_sillage_run_finished_at"), "sillage_run", ["finished_at"], unique=False
    )
    op.create_table(
        "sillage_space",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("secret_hash", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "used_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sillage_space")),
        sa.UniqueConstraint("secret_hash", name=op.f("uq_sillage_space_secret_hash")),
    )
    op.create_index(
        op.f("ix_sillage_space_used_at"), "sillage_space", ["used_at"], unique=False
    )
    op.create_table(
        "sillage_match",
        sa.Column("component_id", sa.Integer(), nullable=False),
        sa.Column("advisory_id", sa.String(length=100), nullable=False),
        sa.Column("found_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("gone_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["advisory_id"],
            ["sillage_advisory.id"],
            name=op.f("fk_sillage_match_advisory_id_sillage_advisory"),
        ),
        sa.ForeignKeyConstraint(
            ["component_id"],
            ["sillage_component.id"],
            name=op.f("fk_sillage_match_component_id_sillage_component"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "component_id", "advisory_id", name=op.f("pk_sillage_match")
        ),
    )
    op.create_index(
        op.f("ix_sillage_match_advisory_id"),
        "sillage_match",
        ["advisory_id"],
        unique=False,
    )
    op.create_table(
        "sillage_product",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column(
            "private_prefixes", postgresql.ARRAY(sa.String(length=100)), nullable=False
        ),
        sa.Column("demo", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["space_id"],
            ["sillage_space.id"],
            name=op.f("fk_sillage_product_space_id_sillage_space"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sillage_product")),
        sa.UniqueConstraint(
            "space_id", "name", name=op.f("uq_sillage_product_space_id_name")
        ),
    )
    op.create_table(
        "sillage_token",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("secret_hash", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["sillage_product.id"],
            name=op.f("fk_sillage_token_product_id_sillage_product"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sillage_token")),
        sa.UniqueConstraint("secret_hash", name=op.f("uq_sillage_token_secret_hash")),
    )
    op.create_index(
        op.f("ix_sillage_token_product_id"),
        "sillage_token",
        ["product_id"],
        unique=False,
    )
    op.create_table(
        "sillage_version",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("shipped_on", sa.Date(), nullable=False),
        sa.Column("supported_until", sa.Date(), nullable=True),
        sa.Column("customers", sa.Integer(), nullable=True),
        sa.Column("format", sa.String(length=40), nullable=False),
        sa.Column("digest", sa.String(length=64), nullable=False),
        sa.Column("component_count", sa.Integer(), nullable=False),
        sa.Column("skipped", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("first_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("check_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["product_id"],
            ["sillage_product.id"],
            name=op.f("fk_sillage_version_product_id_sillage_product"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sillage_version")),
        sa.UniqueConstraint(
            "product_id", "name", name=op.f("uq_sillage_version_product_id_name")
        ),
    )
    op.create_index(
        "ix_sillage_version_check_requested_at",
        "sillage_version",
        ["check_requested_at"],
        unique=False,
        postgresql_where=sa.text("check_requested_at IS NOT NULL"),
    )
    op.create_table(
        "sillage_decision",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("vulnerability", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("justification", sa.String(length=40), nullable=False),
        sa.Column("detail", sa.String(length=1000), nullable=False),
        sa.Column("fixed_in", sa.String(length=64), nullable=False),
        sa.Column("author", sa.String(length=60), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(status = 'fixed') = (fixed_in <> '')",
            name=op.f("ck_sillage_decision_fixed_in"),
        ),
        sa.CheckConstraint(
            "(status = 'not_affected') = (justification <> '')",
            name=op.f("ck_sillage_decision_justification"),
        ),
        sa.CheckConstraint(
            "status IN ('investigating', 'affected', 'not_affected', 'fixed')",
            name=op.f("ck_sillage_decision_status"),
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["sillage_version.id"],
            name=op.f("fk_sillage_decision_version_id_sillage_version"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sillage_decision")),
    )
    op.create_index(
        op.f("ix_sillage_decision_version_id"),
        "sillage_decision",
        ["version_id"],
        unique=False,
    )
    op.create_table(
        "sillage_version_component",
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("component_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["component_id"],
            ["sillage_component.id"],
            name=op.f("fk_sillage_version_component_component_id_sillage_component"),
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["sillage_version.id"],
            name=op.f("fk_sillage_version_component_version_id_sillage_version"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "version_id", "component_id", name=op.f("pk_sillage_version_component")
        ),
    )
    op.create_index(
        op.f("ix_sillage_version_component_component_id"),
        "sillage_version_component",
        ["component_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_sillage_version_component_component_id"),
        table_name="sillage_version_component",
    )
    op.drop_table("sillage_version_component")
    op.drop_index(op.f("ix_sillage_decision_version_id"), table_name="sillage_decision")
    op.drop_table("sillage_decision")
    op.drop_index(
        "ix_sillage_version_check_requested_at",
        table_name="sillage_version",
        postgresql_where=sa.text("check_requested_at IS NOT NULL"),
    )
    op.drop_table("sillage_version")
    op.drop_index(op.f("ix_sillage_token_product_id"), table_name="sillage_token")
    op.drop_table("sillage_token")
    op.drop_table("sillage_product")
    op.drop_index(op.f("ix_sillage_match_advisory_id"), table_name="sillage_match")
    op.drop_table("sillage_match")
    op.drop_index(op.f("ix_sillage_space_used_at"), table_name="sillage_space")
    op.drop_table("sillage_space")
    op.drop_index(op.f("ix_sillage_run_finished_at"), table_name="sillage_run")
    op.drop_table("sillage_run")
    op.drop_index(
        op.f("ix_sillage_component_checked_at"), table_name="sillage_component"
    )
    op.drop_table("sillage_component")
    op.drop_table("sillage_advisory")
