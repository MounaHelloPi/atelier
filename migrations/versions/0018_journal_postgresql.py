"""journal en ajout seul sur PostgreSQL (ADR 0016, ADR 0048)

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-24
"""

from collections.abc import Sequence

from alembic import op

from atelier.events import POSTGRESQL_APPEND_ONLY

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """SQLite a ses déclencheurs depuis la 0001."""
    if op.get_bind().dialect.name == "postgresql":
        for sql in POSTGRESQL_APPEND_ONLY:
            op.execute(sql)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER event_append_only ON event")
        op.execute("DROP FUNCTION event_append_only()")
