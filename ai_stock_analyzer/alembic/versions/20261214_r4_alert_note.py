"""Add an optional note to alert rules (e.g. "Stop loss rencana")."""

import sqlalchemy as sa

from alembic import op

revision = "r4_alert_note"
down_revision = "r3_security"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("alert_rules") as batch:
        batch.add_column(sa.Column("note", sa.String(length=120), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("alert_rules") as batch:
        batch.drop_column("note")
