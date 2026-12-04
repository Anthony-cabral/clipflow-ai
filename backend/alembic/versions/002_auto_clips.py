"""Add automatic clip options and results."""

from alembic import op
import sqlalchemy as sa

revision = "002_auto_clips"
down_revision = "001_jobs"


def upgrade():
    op.add_column("jobs", sa.Column("mode", sa.String(10), nullable=False, server_default="manual"))
    op.add_column("jobs", sa.Column("max_clips", sa.Integer(), nullable=False, server_default="3"))
    op.add_column("jobs", sa.Column("min_score", sa.Integer(), nullable=False, server_default="55"))
    op.add_column("jobs", sa.Column("clips", sa.JSON(), nullable=False, server_default="[]"))


def downgrade():
    for column in ("clips", "min_score", "max_clips", "mode"):
        op.drop_column("jobs", column)
