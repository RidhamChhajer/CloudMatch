"""Durable coordinator health independent of HTTP process liveness."""
from alembic import op
import sqlalchemy as sa

revision = "0012"
down_revision = "0011"
branch_labels = depends_on = None


def upgrade():
    op.create_table("service_heartbeats", sa.Column("name", sa.String(32), primary_key=True), sa.Column("observed_at", sa.Float(), nullable=False),
        sa.Column("build_id", sa.String(100), nullable=False), sa.Column("last_error", sa.String(100)))


def downgrade():
    op.drop_table("service_heartbeats")
