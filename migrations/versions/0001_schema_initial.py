"""schema initial

Revision ID: 0001
Revises:
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from atelier.events import APPEND_ONLY_TRIGGERS

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enum(*values: str) -> sa.Enum:
    return sa.Enum(*values, native_enum=False, length=32)


ORDER_STATUS = _enum("draft", "launched", "cutting", "in_production", "partially_delivered", "done")
CARD_KIND = _enum("cutting", "batch", "rework")
CARD_STATUS = _enum("todo", "in_progress", "paused", "done")
PLAN_STATUS = _enum("proposed", "validated", "rejected", "superseded")
PUNCH_KIND = _enum("arrival", "departure", "exit", "return", "card_start", "card_end")


def upgrade() -> None:
    op.create_table(
        "operation",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(32), nullable=False, unique=True),
        sa.Column("name", sa.String(200), nullable=False),
    )
    op.create_table(
        "article",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
    )
    op.create_table(
        "worker",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(16), nullable=False, unique=True),
        sa.Column("first_name", sa.String(100), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "plan",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("status", PLAN_STATUS, nullable=False),
    )
    op.create_table(
        "event",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("kind", sa.String(64), nullable=False),
        sa.Column("entity", sa.String(32), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("actor", sa.String(32), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
    )
    op.create_table(
        "variant",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("article_id", sa.Integer(), sa.ForeignKey("article.id"), nullable=False),
        sa.Column("sku", sa.String(64), nullable=False, unique=True),
    )
    op.create_table(
        "tech_sheet",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "article_id", sa.Integer(), sa.ForeignKey("article.id"), nullable=False, unique=True
        ),
        sa.Column("instructions", sa.Text(), nullable=False),
    )
    op.create_table(
        "tech_sheet_step",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("sheet_id", sa.Integer(), sa.ForeignKey("tech_sheet.id"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("operation_id", sa.Integer(), sa.ForeignKey("operation.id"), nullable=False),
        sa.Column("estimated_seconds_per_piece", sa.Integer(), nullable=False),
        sa.UniqueConstraint("sheet_id", "position"),
        sa.CheckConstraint("estimated_seconds_per_piece > 0", name="ck_sheet_step_estimate"),
    )
    op.create_table(
        "production_order",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("article_id", sa.Integer(), sa.ForeignKey("article.id"), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("urgent", sa.Boolean(), nullable=False),
        sa.Column("status", ORDER_STATUS, nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
    )
    op.create_table(
        "skill",
        sa.Column("worker_id", sa.Integer(), sa.ForeignKey("worker.id"), primary_key=True),
        sa.Column("operation_id", sa.Integer(), sa.ForeignKey("operation.id"), primary_key=True),
    )
    op.create_table(
        "order_line",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("production_order.id"), nullable=False),
        sa.Column("variant_id", sa.Integer(), sa.ForeignKey("variant.id"), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.UniqueConstraint("order_id", "variant_id"),
        sa.CheckConstraint("quantity > 0", name="ck_order_line_quantity"),
    )
    op.create_table(
        "order_step",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("production_order.id"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("operation_id", sa.Integer(), sa.ForeignKey("operation.id"), nullable=False),
        sa.Column("estimated_seconds_per_piece", sa.Integer(), nullable=False),
        sa.UniqueConstraint("order_id", "position"),
        sa.CheckConstraint("estimated_seconds_per_piece > 0", name="ck_order_step_estimate"),
    )
    op.create_table(
        "card",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("production_order.id"), nullable=False),
        sa.Column("kind", CARD_KIND, nullable=False),
        sa.Column("operation_id", sa.Integer(), sa.ForeignKey("operation.id"), nullable=True),
        sa.Column("variant_id", sa.Integer(), sa.ForeignKey("variant.id"), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("status", CARD_STATUS, nullable=False),
        sa.CheckConstraint("quantity >= 0", name="ck_card_quantity"),
    )
    op.create_table(
        "punch",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("worker_id", sa.Integer(), sa.ForeignKey("worker.id"), nullable=False),
        sa.Column("kind", PUNCH_KIND, nullable=False),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("card_id", sa.Integer(), sa.ForeignKey("card.id"), nullable=True),
    )
    op.create_table(
        "assignment",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("plan_id", sa.Integer(), sa.ForeignKey("plan.id"), nullable=False),
        sa.Column("card_id", sa.Integer(), sa.ForeignKey("card.id"), nullable=False),
        sa.Column("worker_id", sa.Integer(), sa.ForeignKey("worker.id"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.UniqueConstraint("plan_id", "card_id"),
    )
    if op.get_bind().dialect.name == "sqlite":
        for sql in APPEND_ONLY_TRIGGERS:
            op.execute(sql)


def downgrade() -> None:
    for table in (
        "assignment",
        "punch",
        "card",
        "order_step",
        "order_line",
        "skill",
        "production_order",
        "tech_sheet_step",
        "tech_sheet",
        "variant",
        "event",
        "plan",
        "worker",
        "article",
        "operation",
    ):
        op.drop_table(table)
