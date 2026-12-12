"""retouches : temps estimé et contrôle sur la carte, résultat par variante

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("card") as batch:
        batch.add_column(sa.Column("estimated_minutes", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("checked_at", sa.DateTime(), nullable=True))
        batch.create_check_constraint("ck_card_estimated_minutes", "estimated_minutes > 0")
    op.create_table(
        "rework_result",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("production_order.id"), nullable=False),
        sa.Column("variant_id", sa.Integer(), sa.ForeignKey("variant.id"), nullable=False),
        sa.Column("sellable", sa.Integer(), nullable=False),
        sa.Column("scrap", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "sellable >= 0 AND scrap >= 0 AND sellable + scrap > 0",
            name="ck_rework_result_quantity",
        ),
    )


def downgrade() -> None:
    op.drop_table("rework_result")
    with op.batch_alter_table("card") as batch:
        batch.drop_constraint("ck_card_estimated_minutes", type_="check")
        batch.drop_column("checked_at")
        batch.drop_column("estimated_minutes")
