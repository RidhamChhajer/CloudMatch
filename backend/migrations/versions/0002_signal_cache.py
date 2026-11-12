"""Persist last-known signal values across application restarts."""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"


def upgrade():
    op.create_table("signal_cache", sa.Column("candidate_id", sa.String(100), primary_key=True), sa.Column("snapshot", sa.JSON, nullable=False))


def downgrade():
    op.drop_table("signal_cache")
