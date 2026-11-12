"""Workspace-owned credentials; never adopt installation accounts automatically."""
from alembic import op
import sqlalchemy as sa

revision = "0015"
down_revision = "0014"
branch_labels = depends_on = None


def upgrade():
    op.create_table("cloud_connections",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("provider", sa.String(10), nullable=False), sa.Column("region", sa.String(100), nullable=False),
        sa.Column("name", sa.String(120), nullable=False), sa.Column("configuration", sa.JSON(), nullable=False),
        sa.Column("encrypted_credentials", sa.String(32768), nullable=False),
        sa.Column("revision", sa.String(36), nullable=False), sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("state", sa.String(32), nullable=False), sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("project_id", "provider", "region"))
    op.create_index("ix_cloud_connections_project_id", "cloud_connections", ["project_id"])


def downgrade():
    op.drop_table("cloud_connections")
