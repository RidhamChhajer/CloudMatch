"""Native container completion is distinct from verified artifact completion."""
from alembic import op
import sqlalchemy as sa
revision = "0016"
down_revision = "0015"
branch_labels = depends_on = None


def upgrade():
    op.add_column("attempts", sa.Column("native", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column("attempts", "native")
