"""conversation de la propriétaire avec l'agent et cartes de confirmation (ADR 0025)

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CARD_STATUSES = ("pending", "confirmed", "refused", "replaced", "invalid")


def upgrade() -> None:
    op.create_table(
        "chat_message",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column(
            "author", sa.Enum("owner", "agent", native_enum=False, length=32), nullable=False
        ),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("screen", sa.String(200)),
        sa.Column("outage", sa.String(32)),
        sa.Column("reply_to_id", sa.Integer(), sa.ForeignKey("chat_message.id"), unique=True),
    )
    op.create_table(
        "chat_card",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("message_id", sa.Integer(), sa.ForeignKey("chat_message.id"), nullable=False),
        sa.Column("kind", sa.Enum("order", "launch", native_enum=False, length=32), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.Enum(*CARD_STATUSES, native_enum=False, length=32), nullable=False),
        sa.Column("error", sa.JSON()),
        sa.Column("decided_at", sa.DateTime()),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("production_order.id")),
    )
    op.create_index(
        "uq_chat_card_one_pending",
        "chat_card",
        ["status"],
        unique=True,
        sqlite_where=sa.text("status = 'pending'"),
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_index("uq_chat_card_one_pending", table_name="chat_card")
    op.drop_table("chat_card")
    op.drop_table("chat_message")
