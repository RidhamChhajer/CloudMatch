"""Durable artifact nodes, reserved outputs and fenced physical submissions."""
from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"
branch_labels = depends_on = None


def upgrade():
    op.add_column("tasks", sa.Column("cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("assets", sa.Column("reserved_bytes", sa.Integer(), nullable=False, server_default="0"))
    op.execute("UPDATE assets SET reserved_bytes = size_bytes")
    with op.batch_alter_table("parts") as batch:
        batch.add_column(sa.Column("node_key", sa.String(64)))
        batch.add_column(sa.Column("specification", sa.JSON()))
        batch.create_unique_constraint("uq_parts_task_node", ["task_id", "node_key"])
    op.add_column("attempts", sa.Column("claim_token", sa.String(36)))
    op.add_column("attempts", sa.Column("lease_expires_at", sa.Float()))
    op.execute("UPDATE attempts SET status='submission_unknown', error='Legacy submission interrupted; reconcile before retrying' WHERE status='submitting'")
    op.create_table("node_outputs", sa.Column("part_id", sa.String(36), sa.ForeignKey("parts.id"), primary_key=True),
        sa.Column("port", sa.String(64), primary_key=True), sa.Column("asset_id", sa.String(36), sa.ForeignKey("assets.id"), nullable=False, unique=True))


def downgrade():
    op.drop_table("node_outputs")
    op.drop_column("attempts", "lease_expires_at")
    op.drop_column("attempts", "claim_token")
    with op.batch_alter_table("parts") as batch:
        batch.drop_constraint("uq_parts_task_node", type_="unique")
        batch.drop_column("specification")
        batch.drop_column("node_key")
    op.drop_column("assets", "reserved_bytes")
    op.drop_column("tasks", "cancel_requested")
