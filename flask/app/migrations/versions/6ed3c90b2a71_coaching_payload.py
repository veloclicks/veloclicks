"""Save prepared activity coaching payloads."""

from alembic import op
import sqlalchemy as sa

revision = "6ed3c90b2a71"
down_revision = "e1322af018c9"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("vc_activity_analytics", sa.Column("coaching_payload", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("vc_activity_analytics", "coaching_payload")
