"""Opt-in daily AI analysis for watchlist stocks, and a marker for jobs it creates."""

import sqlalchemy as sa

from alembic import op

revision = "r5_auto_analysis"
down_revision = "r4_alert_note"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(
            sa.Column("auto_analysis_limit", sa.Integer(), nullable=False, server_default="0")
        )
    with op.batch_alter_table("analysis_jobs") as batch:
        batch.add_column(
            sa.Column("automatic", sa.Boolean(), nullable=False, server_default=sa.false())
        )


def downgrade() -> None:
    with op.batch_alter_table("analysis_jobs") as batch:
        batch.drop_column("automatic")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("auto_analysis_limit")
