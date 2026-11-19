"""Add Supabase authentication fields to User model."""

import sqlalchemy as sa
from alembic import op

revision = "0007_supabase_auth"
down_revision = "0006_exact_delivery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {c["name"] for c in inspector.get_columns("users")}
    indexes = {i["name"] for i in inspector.get_indexes("users")}

    with op.batch_alter_table("users") as batch:
        if "supabase_user_id" not in columns:
            batch.add_column(sa.Column("supabase_user_id", sa.String(64), nullable=True))
        if "email" not in columns:
            batch.add_column(sa.Column("email", sa.String(255), nullable=True))
        if "avatar_url" not in columns:
            batch.add_column(sa.Column("avatar_url", sa.String(1024), nullable=True))
        batch.alter_column("github_user_id", existing_type=sa.BigInteger(), nullable=True)

    if "ix_users_supabase_user_id" not in indexes:
        op.create_index("ix_users_supabase_user_id", "users", ["supabase_user_id"], unique=True)
    if "ix_users_email" not in indexes:
        op.create_index("ix_users_email", "users", ["email"], unique=True)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    indexes = {i["name"] for i in inspector.get_indexes("users")}

    if "ix_users_email" in indexes:
        op.drop_index("ix_users_email", table_name="users")
    if "ix_users_supabase_user_id" in indexes:
        op.drop_index("ix_users_supabase_user_id", table_name="users")

    # Remove any users lacking a github_user_id before restoring NOT NULL constraint
    op.execute("DELETE FROM users WHERE github_user_id IS NULL")

    with op.batch_alter_table("users") as batch:
        batch.alter_column("github_user_id", existing_type=sa.BigInteger(), nullable=False)
        batch.drop_column("avatar_url")
        batch.drop_column("email")
        batch.drop_column("supabase_user_id")
