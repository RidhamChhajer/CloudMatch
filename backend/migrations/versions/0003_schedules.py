"""Durable recurrence and longer provider operation identifiers."""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"


def upgrade():
    with op.batch_alter_table("executions") as batch:
        batch.alter_column("provider_job_id", existing_type=sa.String(300), type_=sa.String(1024))
    op.create_table("schedules", sa.Column("id", sa.String(36), primary_key=True), sa.Column("workload_id", sa.String(36), sa.ForeignKey("workloads.id"), nullable=False), sa.Column("interval_minutes", sa.Integer, nullable=False), sa.Column("enabled", sa.Boolean, nullable=False), sa.Column("next_run_at", sa.String(40), nullable=False), sa.Column("last_allocation_id", sa.String(36), sa.ForeignKey("allocations.id")), sa.Column("last_error", sa.String(1000)), sa.Column("created_at", sa.String(40), nullable=False))
    op.create_index("ix_schedules_workload_id", "schedules", ["workload_id"])
    op.create_index("ix_schedules_next_run_at", "schedules", ["next_run_at"])


def downgrade():
    op.drop_table("schedules")
    with op.batch_alter_table("executions") as batch:
        batch.alter_column("provider_job_id", existing_type=sa.String(1024), type_=sa.String(300))
