"""Do not turn a dry-run schedule into paid work after a mode switch."""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"


def upgrade():
    op.add_column("schedules", sa.Column("mode", sa.String(20), nullable=False, server_default="dry_run"))


def downgrade():
    op.drop_column("schedules", "mode")
