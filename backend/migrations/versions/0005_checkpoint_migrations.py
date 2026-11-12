"""Durable cooperative checkpoint/resume handoff, one migration per source."""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"


def upgrade():
    op.create_table("job_migrations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("source_execution_id", sa.String(36), sa.ForeignKey("executions.id"), unique=True, nullable=False),
        sa.Column("allocation_id", sa.String(36), sa.ForeignKey("allocations.id"), nullable=False),
        sa.Column("candidate_id", sa.String(100), nullable=False),
        sa.Column("replacement_execution_id", sa.String(36), sa.ForeignKey("executions.id"), unique=True),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("checkpoint", sa.JSON), sa.Column("error_message", sa.String(1000)),
        sa.Column("created_at", sa.String(40), nullable=False))


def downgrade():
    op.drop_table("job_migrations")
