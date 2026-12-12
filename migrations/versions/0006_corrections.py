"""corrections de pointage : ajout ou annulation, motif, jamais de modification

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "punch_correction",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("punch_id", sa.Integer(), sa.ForeignKey("punch.id"), nullable=False),
        sa.Column("action", sa.Enum("add", "cancel", native_enum=False, length=32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("actor", sa.String(32), nullable=False),
        sa.UniqueConstraint("punch_id", "action"),
    )


def downgrade() -> None:
    op.drop_table("punch_correction")
