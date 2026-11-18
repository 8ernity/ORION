"""Bind GitHub account-linking requests to the initiating ORION identity."""

import sqlalchemy as sa
from alembic import op

revision = "0008_oauth_account_binding"
down_revision = "0007_supabase_auth"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("oauth_states") as batch:
        batch.add_column(sa.Column("initiating_user_id", sa.String(36), nullable=True))
        batch.create_foreign_key(
            "fk_oauth_states_initiating_user", "users", ["initiating_user_id"], ["id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("oauth_states") as batch:
        batch.drop_constraint("fk_oauth_states_initiating_user", type_="foreignkey")
        batch.drop_column("initiating_user_id")
