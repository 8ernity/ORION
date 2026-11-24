"""Persist the source commit for interactive repository sessions."""

import sqlalchemy as sa
from alembic import op

revision = "0010_session_source_binding"
down_revision = "0009_security_monitoring"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("pinned_commit_sha", sa.String(40), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("sessions") as batch:
        batch.drop_column("pinned_commit_sha")
