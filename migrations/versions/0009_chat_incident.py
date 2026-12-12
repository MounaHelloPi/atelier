"""imprévu enregistré par une carte du chat (tâche 3.5, ADR 0025)

Les nouvelles sortes de carte (incident, plan) n'ont pas besoin de migration : la colonne `kind`
est un texte sans contrainte.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-12
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("chat_card") as batch:
        batch.add_column(sa.Column("incident_id", sa.Integer()))
        batch.create_foreign_key("fk_chat_card_incident", "incident", ["incident_id"], ["id"])


def downgrade() -> None:
    with op.batch_alter_table("chat_card") as batch:
        batch.drop_constraint("fk_chat_card_incident", type_="foreignkey")
        batch.drop_column("incident_id")
