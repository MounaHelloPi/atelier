"""machines : nom, opération et panne en cours

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "machine",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("operation_id", sa.Integer(), sa.ForeignKey("operation.id"), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("down_since", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("machine")
