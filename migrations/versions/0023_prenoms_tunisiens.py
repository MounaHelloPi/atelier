"""prénoms tunisiens pour les ouvrières des données de départ

Une base déjà remplie garde tout son travail : seul le prénom change, et seulement si c'est encore
celui des données de départ. Une ouvrière ajoutée ou un prénom déjà pris n'est pas touché.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Code, ancien prénom, nouveau prénom.
NAMES = (
    ("C01", "Henriette", "Hela"),
    ("C02", "Capucine", "Emna"),
    ("C03", "Michèle", "Sonia"),
    ("C04", "Valentine", "Rim"),
    ("C05", "Marine", "Yosra"),
    ("C06", "Véronique", "Olfa"),
)
RENAME = sa.text(
    "UPDATE worker SET first_name = :new WHERE code = :code AND first_name = :old "
    "AND NOT EXISTS (SELECT 1 FROM worker AS other WHERE lower(other.first_name) = lower(:new))"
)


def upgrade() -> None:
    for code, old, new in NAMES:
        op.execute(RENAME.bindparams(code=code, old=old, new=new))


def downgrade() -> None:
    for code, old, new in NAMES:
        op.execute(RENAME.bindparams(code=code, old=new, new=old))
