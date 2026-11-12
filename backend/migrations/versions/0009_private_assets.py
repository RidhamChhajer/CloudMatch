"""Private version-pinned assets and transactional project storage reservations."""
from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = depends_on = None


def upgrade():
    op.add_column("projects", sa.Column("storage_reserved_bytes", sa.Integer(), nullable=False, server_default="0"))
    op.create_table("assets", sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False), sa.Column("object_key", sa.String(255), nullable=False, unique=True),
        sa.Column("size_bytes", sa.Integer(), nullable=False), sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False), sa.Column("version_id", sa.String(1024)),
        sa.Column("inspection", sa.JSON()), sa.Column("created_at", sa.String(40), nullable=False))
    op.create_index("ix_assets_project_id", "assets", ["project_id"])


def downgrade():
    op.drop_table("assets")
    op.drop_column("projects", "storage_reserved_bytes")
