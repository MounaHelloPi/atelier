"""pièces inconnues de la boutique, gardées à l'atelier (ADR 0064)

Revision ID: 0021
Revises: 0020
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("shipment_line", sa.Column("unknown_at", sa.DateTime(), nullable=True))
    op.add_column("shipment_line", sa.Column("kept_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("shipment_line", "kept_at")
    op.drop_column("shipment_line", "unknown_at")
