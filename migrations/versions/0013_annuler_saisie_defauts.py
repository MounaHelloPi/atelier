"""pièces abîmées : saisies numérotées ; une saisie annulée reste, avec sa date d'annulation

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("defect") as batch:
        batch.add_column(sa.Column("entry", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("cancelled_at", sa.DateTime(), nullable=True))
    # Saisies déjà faites : une ligne, une saisie.
    op.execute("UPDATE defect SET entry = id")


def downgrade() -> None:
    with op.batch_alter_table("defect") as batch:
        batch.drop_column("cancelled_at")
        batch.drop_column("entry")
