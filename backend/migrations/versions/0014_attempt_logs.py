"""Bounded private program logs, separate from task list/status responses."""
from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013"
branch_labels = depends_on = None


def upgrade():
    op.add_column("attempts", sa.Column("log_text", sa.String(32768)))
    op.add_column("attempts", sa.Column("logs_available", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("attempts", sa.Column("logs_truncated", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    for name in ("logs_truncated", "logs_available", "log_text"):
        op.drop_column("attempts", name)
