"""Replace active single-job orchestration; retain previous tables as history."""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = depends_on = None


def upgrade():
    op.create_table("tasks",
        sa.Column("id", sa.String(36), primary_key=True), sa.Column("name", sa.String(120), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False), sa.Column("headers", sa.JSON(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False), sa.Column("input_bytes", sa.Integer(), nullable=False),
        sa.Column("input_sha256", sa.String(64), nullable=False), sa.Column("status", sa.String(32), nullable=False),
        sa.Column("approved_plan_id", sa.String(36)), sa.Column("result", sa.JSON()),
        sa.Column("created_at", sa.String(40), nullable=False), sa.Column("finished_at", sa.String(40)))
    op.create_table("plans", sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("task_id", sa.String(36), sa.ForeignKey("tasks.id"), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False), sa.Column("created_at", sa.String(40), nullable=False))
    op.create_index("ix_plans_task_id", "plans", ["task_id"])
    op.create_table("parts", sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("task_id", sa.String(36), sa.ForeignKey("tasks.id"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False), sa.Column("records", sa.JSON(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False), sa.Column("status", sa.String(32), nullable=False),
        sa.Column("result", sa.JSON()), sa.UniqueConstraint("task_id", "position"))
    op.create_index("ix_parts_task_id", "parts", ["task_id"])
    op.create_table("attempts", sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("part_id", sa.String(36), sa.ForeignKey("parts.id"), nullable=False),
        sa.Column("plan_id", sa.String(36), sa.ForeignKey("plans.id"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False), sa.Column("candidate_id", sa.String(100), nullable=False),
        sa.Column("provider_job_id", sa.String(1024), unique=True), sa.Column("status", sa.String(32), nullable=False),
        sa.Column("result", sa.JSON()), sa.Column("error", sa.String(1000)),
        sa.Column("created_at", sa.String(40), nullable=False), sa.Column("started_at", sa.String(40)),
        sa.Column("finished_at", sa.String(40)), sa.UniqueConstraint("part_id", "number"))
    op.create_index("ix_attempts_part_id", "attempts", ["part_id"])
    op.create_index("ix_attempts_status", "attempts", ["status"])


def downgrade():
    for name in ("attempts", "parts", "plans", "tasks"):
        op.drop_table(name)
