"""Cache bounded logs and downloadable text outputs for completed jobs."""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = depends_on = None


def upgrade():
    op.add_column("executions", sa.Column("evidence", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("executions", "evidence")
