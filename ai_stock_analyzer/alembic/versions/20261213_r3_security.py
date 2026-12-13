"""Add per-account login lockout columns."""

import sqlalchemy as sa

from alembic import op

revision = "r3_security"
down_revision = "r2_product"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(
            sa.Column(
                "failed_login_attempts", sa.Integer(), nullable=False, server_default="0"
            )
        )
        batch.add_column(sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("locked_until")
        batch.drop_column("failed_login_attempts")
