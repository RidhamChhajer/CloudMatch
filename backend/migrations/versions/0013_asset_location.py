"""Persist storage origin; existing unknown locations must not satisfy residency."""
from alembic import op
import sqlalchemy as sa

revision = "0013"
down_revision = "0012"
branch_labels = depends_on = None


def upgrade():
    op.add_column("assets", sa.Column("bucket", sa.String(255)))
    op.add_column("assets", sa.Column("region", sa.String(100)))
    op.add_column("assets", sa.Column("country_code", sa.String(2)))


def downgrade():
    for name in ("country_code", "region", "bucket"):
        op.drop_column("assets", name)
