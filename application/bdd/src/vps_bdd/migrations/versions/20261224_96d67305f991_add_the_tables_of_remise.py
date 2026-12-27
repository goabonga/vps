# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""add the tables of remise."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "96d67305f991"
down_revision: str | Sequence[str] | None = "2923bcc7d720"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TODAY = """
CREATE FUNCTION remise_today() RETURNS date LANGUAGE sql STABLE
RETURN (now() AT TIME ZONE 'Europe/Paris')::date
"""

# What is not back after its last day has no last day any more. A promise that nobody came to take
# ends with its days.
TAKEN = """
CREATE VIEW remise_taken AS
SELECT item_id, loan_id, NULL::uuid AS hold_id, held AS quantity, first_day,
    CASE WHEN last_day < remise_today() THEN 'infinity' ELSE last_day END AS last_day
FROM remise_line
WHERE held > 0 AND (went IS NOT NULL OR last_day >= remise_today())
UNION ALL
SELECT item_id, loan_id, id, quantity, since,
    CASE WHEN until >= remise_today() THEN until ELSE 'infinity' END
FROM remise_hold
"""

# The sum only grows on a day when something is taken: only these days are looked at.
PEAK = """
CREATE FUNCTION remise_peak(item uuid, from_day date, to_day date) RETURNS bigint
LANGUAGE sql STABLE
BEGIN ATOMIC
    SELECT coalesce(max(total), 0) FROM (
        SELECT sum(taken.quantity) AS total
        FROM (
            SELECT from_day AS day
            UNION
            SELECT first_day FROM remise_taken
            WHERE item_id = item AND first_day > from_day AND first_day <= to_day
        ) AS days
        JOIN remise_taken AS taken ON taken.item_id = item
            AND days.day BETWEEN taken.first_day AND taken.last_day
        GROUP BY days.day
    ) AS totals;
END
"""

# The item is written first: whoever promises it at the same time waits for the end of this
# transaction, then reads what it did. A lock without a write would let a transaction REPEATABLE
# READ go on with what it saw before. A promise that does not grow is not checked, so equipment
# can always leave, come back or be cancelled, even when a fact left less than was promised.
CHECK = """
CREATE FUNCTION remise_check() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    owned integer;
    peak bigint;
    part record;
BEGIN
    IF NEW.held = 0 THEN
        RETURN NULL;
    END IF;
    UPDATE remise_item SET promises = promises + 1 WHERE id = NEW.item_id
    RETURNING stock INTO owned;
    FOR part IN
        SELECT greatest(new_days.first_day, remise_today()) AS first_day, new_days.last_day
        FROM (
            SELECT NEW.first_day AS first_day, NEW.last_day AS last_day
            WHERE TG_OP = 'INSERT' OR NEW.held > OLD.held OR NEW.item_id <> OLD.item_id
            UNION ALL
            SELECT NEW.first_day, OLD.first_day - 1
            WHERE TG_OP = 'UPDATE' AND NEW.first_day < OLD.first_day
            UNION ALL
            SELECT OLD.last_day + 1, NEW.last_day
            WHERE TG_OP = 'UPDATE' AND NEW.last_day > OLD.last_day
        ) AS new_days
    LOOP
        peak := remise_peak(NEW.item_id, part.first_day, part.last_day);
        IF part.first_day <= part.last_day AND peak > owned THEN
            RAISE EXCEPTION 'not enough of the item % for this promise', NEW.item_id
                USING ERRCODE = 'check_violation', CONSTRAINT = 'remise_promise',
                    TABLE = 'remise_line', DETAIL = peak - owned || ' too many';
        END IF;
    END LOOP;
    RETURN NULL;
END
$$
"""

TRIGGER = """
CREATE TRIGGER remise_check
AFTER INSERT OR UPDATE OF held, item_id, first_day, last_day ON remise_line
FOR EACH ROW EXECUTE FUNCTION remise_check()
"""


def upgrade() -> None:
    op.create_table(
        "remise_shed",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("key_hash", sa.LargeBinary(), nullable=False),
        sa.Column(
            "example", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "used_on", sa.Date(), server_default=sa.text("CURRENT_DATE"), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_remise_shed")),
        sa.UniqueConstraint("key_hash", name=op.f("uq_remise_shed_key_hash")),
    )
    op.create_index(
        op.f("ix_remise_shed_used_on"), "remise_shed", ["used_on"], unique=False
    )
    op.create_table(
        "remise_item",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("shed_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("stock", sa.Integer(), nullable=False),
        sa.Column(
            "promises", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.CheckConstraint("stock >= 0", name=op.f("ck_remise_item_stock")),
        sa.ForeignKeyConstraint(
            ["shed_id"],
            ["remise_shed.id"],
            name=op.f("fk_remise_item_shed_id_remise_shed"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_remise_item")),
        sa.UniqueConstraint(
            "shed_id", "name", name=op.f("uq_remise_item_shed_id_name")
        ),
    )
    op.create_table(
        "remise_loan",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("shed_id", sa.Uuid(), nullable=False),
        sa.Column("borrower", sa.String(length=80), nullable=False),
        sa.Column("contact", sa.String(length=60), server_default="", nullable=False),
        sa.Column("phone", sa.String(length=24), server_default="", nullable=False),
        sa.Column("first_day", sa.Date(), nullable=False),
        sa.Column("last_day", sa.Date(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("went_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("first_day <= last_day", name=op.f("ck_remise_loan_days")),
        sa.ForeignKeyConstraint(
            ["shed_id"],
            ["remise_shed.id"],
            name=op.f("fk_remise_loan_shed_id_remise_shed"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_remise_loan")),
        sa.UniqueConstraint(
            "id",
            "first_day",
            "last_day",
            name=op.f("uq_remise_loan_id_first_day_last_day"),
        ),
    )
    op.create_index(
        op.f("ix_remise_loan_shed_id"), "remise_loan", ["shed_id"], unique=False
    )
    op.create_table(
        "remise_crate",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(length=40), nullable=False),
        sa.Column("tag_hash", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["remise_item.id"],
            name=op.f("fk_remise_crate_item_id_remise_item"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_remise_crate")),
        sa.UniqueConstraint("tag_hash", name=op.f("uq_remise_crate_tag_hash")),
    )
    op.create_index(
        op.f("ix_remise_crate_item_id"), "remise_crate", ["item_id"], unique=False
    )
    op.create_table(
        "remise_handover",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("loan_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("lines", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("note", sa.String(length=300), server_default="", nullable=False),
        sa.Column(
            "done_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("open_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("signed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("signer", sa.String(length=60), server_default="", nullable=False),
        sa.Column("signed_on", sa.String(length=10), server_default="", nullable=False),
        sa.Column("remark", sa.String(length=300), server_default="", nullable=False),
        sa.CheckConstraint(
            "kind IN ('departure', 'return')", name=op.f("ck_remise_handover_kind")
        ),
        sa.ForeignKeyConstraint(
            ["loan_id"],
            ["remise_loan.id"],
            name=op.f("fk_remise_handover_loan_id_remise_loan"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_remise_handover")),
    )
    op.create_index(
        op.f("ix_remise_handover_loan_id"), "remise_handover", ["loan_id"], unique=False
    )
    op.create_table(
        "remise_hold",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("loan_id", sa.Uuid(), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=10), nullable=False),
        sa.Column("since", sa.Date(), nullable=False),
        sa.Column("until", sa.Date(), nullable=True),
        sa.Column("note", sa.String(length=200), server_default="", nullable=False),
        sa.CheckConstraint(
            "reason IN ('dirty', 'broken', 'missing')",
            name=op.f("ck_remise_hold_reason"),
        ),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_remise_hold_quantity")),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["remise_item.id"],
            name=op.f("fk_remise_hold_item_id_remise_item"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["loan_id"],
            ["remise_loan.id"],
            name=op.f("fk_remise_hold_loan_id_remise_loan"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_remise_hold")),
    )
    op.create_index(
        op.f("ix_remise_hold_item_id"), "remise_hold", ["item_id"], unique=False
    )
    op.create_index(
        op.f("ix_remise_hold_loan_id"), "remise_hold", ["loan_id"], unique=False
    )
    op.create_table(
        "remise_line",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("loan_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("first_day", sa.Date(), nullable=False),
        sa.Column("last_day", sa.Date(), nullable=False),
        sa.Column("asked", sa.Integer(), nullable=False),
        sa.Column("held", sa.Integer(), nullable=False),
        sa.Column("went", sa.Integer(), nullable=True),
        sa.Column("good", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("dirty", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("broken", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("missing", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.CheckConstraint(
            "CASE WHEN went IS NULL THEN held IN (0, asked) ELSE held = went - good - dirty - broken - missing END",
            name=op.f("ck_remise_line_held"),
        ),
        sa.CheckConstraint("asked > 0", name=op.f("ck_remise_line_asked")),
        sa.CheckConstraint(
            "held >= 0 AND good >= 0 AND dirty >= 0 AND broken >= 0 AND missing >= 0",
            name=op.f("ck_remise_line_counts"),
        ),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["remise_item.id"],
            name=op.f("fk_remise_line_item_id_remise_item"),
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(
            ["loan_id", "first_day", "last_day"],
            ["remise_loan.id", "remise_loan.first_day", "remise_loan.last_day"],
            name="fk_remise_line_loan",
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_remise_line")),
        sa.UniqueConstraint(
            "loan_id", "item_id", name=op.f("uq_remise_line_loan_id_item_id")
        ),
    )
    op.create_index(
        op.f("ix_remise_line_item_id"), "remise_line", ["item_id"], unique=False
    )
    for statement in (TODAY, TAKEN, PEAK, CHECK, TRIGGER):
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TRIGGER remise_check ON remise_line")
    op.execute("DROP FUNCTION remise_check, remise_peak")
    op.execute("DROP VIEW remise_taken")
    op.execute("DROP FUNCTION remise_today")
    op.drop_index(op.f("ix_remise_line_item_id"), table_name="remise_line")
    op.drop_table("remise_line")
    op.drop_index(op.f("ix_remise_hold_loan_id"), table_name="remise_hold")
    op.drop_index(op.f("ix_remise_hold_item_id"), table_name="remise_hold")
    op.drop_table("remise_hold")
    op.drop_index(op.f("ix_remise_handover_loan_id"), table_name="remise_handover")
    op.drop_table("remise_handover")
    op.drop_index(op.f("ix_remise_crate_item_id"), table_name="remise_crate")
    op.drop_table("remise_crate")
    op.drop_index(op.f("ix_remise_loan_shed_id"), table_name="remise_loan")
    op.drop_table("remise_loan")
    op.drop_table("remise_item")
    op.drop_index(op.f("ix_remise_shed_used_on"), table_name="remise_shed")
    op.drop_table("remise_shed")
