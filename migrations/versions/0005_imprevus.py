"""imprévus : texte libre, reformulation, questions, réponse, journée à compléter

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "incident",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("day_incomplete", sa.Boolean(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("reported", "read", "planned", native_enum=False, length=32),
            nullable=False,
        ),
        sa.Column("reformulation", sa.Text(), nullable=True),
        sa.Column("questions", sa.JSON(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("reading_event_id", sa.Integer(), sa.ForeignKey("event.id"), nullable=True),
        sa.Column("plan_event_id", sa.Integer(), sa.ForeignKey("event.id"), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("incident")
