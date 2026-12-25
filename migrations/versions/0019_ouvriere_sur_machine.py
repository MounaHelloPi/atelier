"""ouvrière placée sur une machine (ADR 0056)

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("machine", sa.Column("worker_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_machine_worker", "machine", "worker", ["worker_id"], ["id"])
    op.create_unique_constraint("uq_machine_worker", "machine", ["worker_id"])


def downgrade() -> None:
    op.drop_constraint("uq_machine_worker", "machine", type_="unique")
    op.drop_constraint("fk_machine_worker", "machine", type_="foreignkey")
    op.drop_column("machine", "worker_id")
