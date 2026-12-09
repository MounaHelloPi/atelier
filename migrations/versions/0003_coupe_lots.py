"""coupe et lots : quantité coupée et numéro de lot sur les cartes

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("card") as batch:
        batch.add_column(sa.Column("cut_quantity", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("batch_number", sa.Integer(), nullable=True))
        batch.create_check_constraint("ck_card_cut_quantity", "cut_quantity >= 0")
        batch.create_unique_constraint(
            "uq_card_batch", ["order_id", "variant_id", "operation_id", "batch_number"]
        )


def downgrade() -> None:
    with op.batch_alter_table("card") as batch:
        batch.drop_constraint("uq_card_batch", type_="unique")
        batch.drop_constraint("ck_card_cut_quantity", type_="check")
        batch.drop_column("batch_number")
        batch.drop_column("cut_quantity")
