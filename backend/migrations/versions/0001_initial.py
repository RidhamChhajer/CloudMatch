"""Workloads, immutable decisions and idempotent execution records."""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None


def upgrade():
    op.create_table("workloads", sa.Column("id", sa.String(36), primary_key=True), sa.Column("name", sa.String(120), nullable=False), sa.Column("task_type", sa.String(40), nullable=False), sa.Column("payload", sa.JSON, nullable=False), sa.Column("classification", sa.JSON, nullable=False), sa.Column("created_at", sa.String(40), nullable=False))
    op.create_table("allocations", sa.Column("id", sa.String(36), primary_key=True), sa.Column("workload_id", sa.String(36), sa.ForeignKey("workloads.id"), nullable=False), sa.Column("status", sa.String(30), nullable=False), sa.Column("snapshot", sa.JSON, nullable=False), sa.Column("created_at", sa.String(40), nullable=False))
    op.create_index("ix_allocations_workload_id", "allocations", ["workload_id"])
    op.create_table("executions", sa.Column("id", sa.String(36), primary_key=True), sa.Column("allocation_id", sa.String(36), sa.ForeignKey("allocations.id"), unique=True, nullable=False), sa.Column("candidate_id", sa.String(100), nullable=False), sa.Column("provider_job_id", sa.String(300), unique=True), sa.Column("mode", sa.String(20), nullable=False), sa.Column("status", sa.String(30), nullable=False), sa.Column("estimated_cost_usd", sa.Float, nullable=False), sa.Column("actual_cost_usd", sa.Float), sa.Column("created_at", sa.String(40), nullable=False), sa.Column("started_at", sa.String(40)), sa.Column("finished_at", sa.String(40)), sa.Column("error_message", sa.String(1000)))
    op.create_index("ix_executions_status", "executions", ["status"])


def downgrade():
    op.drop_table("executions")
    op.drop_table("allocations")
    op.drop_table("workloads")
