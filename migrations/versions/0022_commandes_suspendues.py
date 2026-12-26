"""commandes suspendues par la propriétaire (ADR 0067)

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("production_order", sa.Column("suspended_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("production_order", "suspended_at")
