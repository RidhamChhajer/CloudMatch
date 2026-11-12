"""Scoped identities and revocable sessions; existing tasks remain unowned history."""
from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"
branch_labels = depends_on = None


def upgrade():
    op.create_table("projects", sa.Column("id", sa.String(36), primary_key=True), sa.Column("name", sa.String(120), nullable=False))
    op.create_table("memberships", sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("issuer", sa.String(255), nullable=False), sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id"), nullable=False), sa.Column("role", sa.String(20), nullable=False),
        sa.UniqueConstraint("issuer", "subject", "project_id"))
    op.create_index("ix_memberships_project_id", "memberships", ["project_id"])
    op.create_table("login_sessions", sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("issuer", sa.String(255), nullable=False), sa.Column("subject", sa.String(255), nullable=False), sa.Column("expires_at", sa.Integer(), nullable=False))
    op.create_index("ix_login_sessions_expires_at", "login_sessions", ["expires_at"])
    op.create_table("audit_events", sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("issuer", sa.String(255), nullable=False), sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id")), sa.Column("action", sa.String(120), nullable=False), sa.Column("created_at", sa.String(40), nullable=False))
    with op.batch_alter_table("tasks") as batch:
        batch.add_column(sa.Column("project_id", sa.String(36), nullable=True))
        batch.create_foreign_key("fk_tasks_project_id", "projects", ["project_id"], ["id"])
        batch.create_index("ix_tasks_project_id", ["project_id"])


def downgrade():
    with op.batch_alter_table("tasks") as batch:
        batch.drop_index("ix_tasks_project_id")
        batch.drop_constraint("fk_tasks_project_id", type_="foreignkey")
        batch.drop_column("project_id")
    for name in ("audit_events", "login_sessions", "memberships", "projects"):
        op.drop_table(name)
