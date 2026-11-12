"""Generic task specification and immutable asset references; preserve old history."""
from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"
branch_labels = depends_on = None


def upgrade():
    op.add_column("tasks", sa.Column("specification", sa.JSON(), nullable=True))
    op.add_column("tasks", sa.Column("analysis", sa.JSON(), nullable=True))
    op.create_table("task_assets", sa.Column("task_id", sa.String(36), sa.ForeignKey("tasks.id"), primary_key=True),
        sa.Column("asset_id", sa.String(36), sa.ForeignKey("assets.id"), primary_key=True))
    op.create_index("ix_task_assets_asset_id", "task_assets", ["asset_id"])


def downgrade():
    op.drop_table("task_assets")
    op.drop_column("tasks", "analysis")
    op.drop_column("tasks", "specification")
