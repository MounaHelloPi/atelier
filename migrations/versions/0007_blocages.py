"""blocages déclarés par la propriétaire, sur une opération ou une carte

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "blockage",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "cause",
            sa.Enum("machine", "material", "instruction", "other", native_enum=False, length=32),
            nullable=False,
        ),
        sa.Column("operation_id", sa.Integer(), sa.ForeignKey("operation.id")),
        sa.Column("card_id", sa.Integer(), sa.ForeignKey("card.id")),
        sa.Column("opened_at", sa.DateTime(), nullable=False),
        sa.Column("closed_at", sa.DateTime()),
        sa.CheckConstraint(
            "(operation_id IS NULL) <> (card_id IS NULL)", name="ck_blockage_target"
        ),
    )


def downgrade() -> None:
    op.drop_table("blockage")
