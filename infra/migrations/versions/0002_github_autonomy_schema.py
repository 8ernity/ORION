"""Add GitHub account connection, outbox events, and autonomy controls.

Revision ID: 0002_autonomy
Revises: 0001_initial
Create Date: 2026-11-13 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_autonomy"
down_revision: str | Sequence[str] | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    existing_tables = inspector.get_table_names()

    # 1. Create github_account_connections table if not exists
    if "github_account_connections" not in existing_tables:
        op.create_table(
            "github_account_connections",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False, index=True),
            sa.Column("github_user_id", sa.BigInteger(), nullable=False, unique=True, index=True),
            sa.Column("github_username", sa.String(255), nullable=False),
            sa.Column("access_token_encrypted", sa.Text(), nullable=False),
            sa.Column("scope", sa.String(255), nullable=False, server_default="read:user,user:email"),
            sa.Column("state_nonce", sa.String(255), nullable=True),
            sa.Column("code_verifier", sa.String(255), nullable=True),
            sa.Column("connected_at", sa.DateTime(), nullable=False),
            sa.Column("revoked_at", sa.DateTime(), nullable=True),
        )

    # 2. Create outbox_events table if not exists
    if "outbox_events" not in existing_tables:
        op.create_table(
            "outbox_events",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("event_type", sa.String(100), nullable=False, index=True),
            sa.Column("aggregate_type", sa.String(100), nullable=False, index=True),
            sa.Column("aggregate_id", sa.String(36), nullable=False, index=True),
            sa.Column("payload_json", sa.JSON(), nullable=False),
            sa.Column("status", sa.String(50), nullable=False, server_default="PENDING", index=True),
            sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=False, index=True),
            sa.Column("dispatched_at", sa.DateTime(), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
        )

    # 3. Add columns to installations
    if "installations" in existing_tables:
        install_cols = [c["name"] for c in inspector.get_columns("installations")]
        with op.batch_alter_table("installations") as batch_op:
            if "installation_owner" not in install_cols:
                batch_op.add_column(sa.Column("installation_owner", sa.String(255), nullable=True))
            if "account_type" not in install_cols:
                batch_op.add_column(
                    sa.Column("account_type", sa.String(50), nullable=False, server_default="User")
                )
            if "permissions_json" not in install_cols:
                batch_op.add_column(
                    sa.Column("permissions_json", sa.JSON(), nullable=False, server_default="{}")
                )
            if "target_type" not in install_cols:
                batch_op.add_column(
                    sa.Column("target_type", sa.String(50), nullable=False, server_default="User")
                )
            if "suspended_at" not in install_cols:
                batch_op.add_column(sa.Column("suspended_at", sa.DateTime(), nullable=True))

    # 4. Add columns to repositories
    if "repositories" in existing_tables:
        repo_cols = [c["name"] for c in inspector.get_columns("repositories")]
        with op.batch_alter_table("repositories") as batch_op:
            if "is_private" not in repo_cols:
                batch_op.add_column(
                    sa.Column("is_private", sa.Boolean(), nullable=False, server_default=sa.false())
                )
            if "enable_monitoring" not in repo_cols:
                batch_op.add_column(
                    sa.Column("enable_monitoring", sa.Boolean(), nullable=False, server_default=sa.false())
                )
            if "enable_draft_pr" not in repo_cols:
                batch_op.add_column(
                    sa.Column("enable_draft_pr", sa.Boolean(), nullable=False, server_default=sa.false())
                )
            if "last_synced_at" not in repo_cols:
                batch_op.add_column(sa.Column("last_synced_at", sa.DateTime(), nullable=True))

    # 5. Add workspace_id and unique constraint to provider_credentials
    if "provider_credentials" in existing_tables:
        prov_cols = [c["name"] for c in inspector.get_columns("provider_credentials")]
        with op.batch_alter_table("provider_credentials") as batch_op:
            if "workspace_id" not in prov_cols:
                batch_op.add_column(sa.Column("workspace_id", sa.String(36), nullable=True))
                batch_op.create_foreign_key(
                    "fk_provider_credentials_workspace_id", "workspaces", ["workspace_id"], ["id"]
                )
                batch_op.create_index("ix_provider_credentials_workspace_id", ["workspace_id"])
                batch_op.create_unique_constraint("uq_workspace_provider", ["workspace_id", "provider"])


def downgrade() -> None:
    with op.batch_alter_table("provider_credentials") as batch_op:
        try:
            batch_op.drop_constraint("uq_workspace_provider", type_="unique")
            batch_op.drop_index("ix_provider_credentials_workspace_id")
            batch_op.drop_column("workspace_id")
        except Exception:
            pass

    with op.batch_alter_table("repositories") as batch_op:
        try:
            batch_op.drop_column("last_synced_at")
            batch_op.drop_column("enable_draft_pr")
            batch_op.drop_column("enable_monitoring")
            batch_op.drop_column("is_private")
        except Exception:
            pass

    with op.batch_alter_table("installations") as batch_op:
        try:
            batch_op.drop_column("suspended_at")
            batch_op.drop_column("target_type")
            batch_op.drop_column("permissions_json")
            batch_op.drop_column("account_type")
            batch_op.drop_column("installation_owner")
        except Exception:
            pass

    op.drop_table("outbox_events")
    op.drop_table("github_account_connections")
