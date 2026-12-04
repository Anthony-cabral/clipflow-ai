"""Store one automatic story per day."""

from alembic import op
import sqlalchemy as sa

revision = "003_daily_stories"
down_revision = "002_auto_clips"


def upgrade():
    op.add_column("jobs", sa.Column("story_day", sa.String(10), nullable=True))
    op.add_column("jobs", sa.Column("story_source", sa.String(300), nullable=True))
    op.create_index("ix_jobs_story_day", "jobs", ["story_day"], unique=True)


def downgrade():
    op.drop_index("ix_jobs_story_day", table_name="jobs")
    op.drop_column("jobs", "story_source")
    op.drop_column("jobs", "story_day")
