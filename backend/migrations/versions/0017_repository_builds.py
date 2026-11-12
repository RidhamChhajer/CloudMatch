"""Reviewed customer-funded repository builds, isolated from the API host."""
from alembic import op
import sqlalchemy as sa
revision = "0017"
down_revision = "0016"
branch_labels = depends_on = None


def upgrade():
    op.create_table("repository_builds",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("connection_id", sa.String(36), sa.ForeignKey("cloud_connections.id"), nullable=False),
        sa.Column("connection_revision", sa.String(36), nullable=False), sa.Column("specification", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False), sa.Column("operation", sa.String(1024)),
        sa.Column("result_image", sa.String(512)), sa.Column("error", sa.String(1000)),
        sa.Column("created_at", sa.String(40), nullable=False), sa.Column("started_at", sa.String(40)),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False))
    op.create_index("ix_repository_builds_project_id", "repository_builds", ["project_id"])


def downgrade():
    op.drop_table("repository_builds")
