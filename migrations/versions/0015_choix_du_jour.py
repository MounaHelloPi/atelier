"""choix du jour : commandes et lots que la propriétaire veut faire avancer

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "day_pick",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("production_order.id"), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("variant_id", sa.Integer(), sa.ForeignKey("variant.id"), nullable=True),
        sa.Column("batch_number", sa.Integer(), nullable=True),
        sa.UniqueConstraint("day", "position", name="uq_day_pick_position"),
    )


def downgrade() -> None:
    op.drop_table("day_pick")
