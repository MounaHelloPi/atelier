"""plan : compétence de coupe, règles de planification, origine du plan

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("worker") as batch:
        batch.add_column(
            sa.Column("can_cut", sa.Boolean(), nullable=False, server_default=sa.false())
        )
    op.create_table(
        "planning_rules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False, unique=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    with op.batch_alter_table("plan") as batch:
        batch.add_column(
            sa.Column(
                "source",
                sa.Enum("agent", "manual", native_enum=False, length=32),
                nullable=False,
                server_default="agent",
            )
        )
        batch.add_column(sa.Column("decision_event_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("alerts", sa.JSON(), nullable=False, server_default="[]"))
        batch.add_column(sa.Column("unassigned", sa.JSON(), nullable=False, server_default="[]"))
        batch.create_foreign_key("fk_plan_decision_event", "event", ["decision_event_id"], ["id"])
    for name, status in (
        ("uq_plan_one_proposed", "proposed"),
        ("uq_plan_one_validated", "validated"),
    ):
        op.create_index(
            name,
            "plan",
            ["status"],
            unique=True,
            sqlite_where=sa.text(f"status = '{status}'"),
            postgresql_where=sa.text(f"status = '{status}'"),
        )


def downgrade() -> None:
    op.drop_index("uq_plan_one_validated", table_name="plan")
    op.drop_index("uq_plan_one_proposed", table_name="plan")
    with op.batch_alter_table("plan") as batch:
        batch.drop_constraint("fk_plan_decision_event", type_="foreignkey")
        batch.drop_column("unassigned")
        batch.drop_column("alerts")
        batch.drop_column("decision_event_id")
        batch.drop_column("source")
    op.drop_table("planning_rules")
    with op.batch_alter_table("worker") as batch:
        batch.drop_column("can_cut")
