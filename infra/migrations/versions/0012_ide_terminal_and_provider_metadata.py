"""Add IDE sandbox runtime, PTY terminal session, and provider credential metadata tables/columns.

Revision ID: 0012_ide_terminal_and_provider_metadata
Revises: 0011_settings_system
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_ide_terminal_and_provider_metadata"
down_revision: str | Sequence[str] | None = "0011_settings_system"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _create_index_safe(table: str, name: str, columns: list[str]) -> None:
    existing = {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table)}
    if name not in existing:
        op.create_index(name, table, columns)


def upgrade() -> None:
    tables = _tables()

    if "provider_credentials" in tables:
        cols = _columns("provider_credentials")
        with op.batch_alter_table("provider_credentials") as batch:
            if "extra_config_json" not in cols:
                batch.add_column(sa.Column("extra_config_json", sa.JSON(), nullable=True))
            if "last_tested_at" not in cols:
                batch.add_column(sa.Column("last_tested_at", sa.DateTime(), nullable=True))
            if "last_test_ok" not in cols:
                batch.add_column(sa.Column("last_test_ok", sa.Boolean(), nullable=True))
            if "last_test_message" not in cols:
                batch.add_column(sa.Column("last_test_message", sa.String(255), nullable=True))

    if "sandbox_runtimes" not in tables:
        op.create_table(
            "sandbox_runtimes",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "session_id",
                sa.String(36),
                sa.ForeignKey("sessions.id", ondelete="CASCADE"),
                nullable=False,
                unique=True,
            ),
            sa.Column("workspace_id", sa.String(36), nullable=False),
            sa.Column("repo_id", sa.String(36), nullable=True),
            sa.Column("sandbox_id", sa.String(100), nullable=False, unique=True),
            sa.Column("runtime_type", sa.String(50), nullable=False, server_default="local_isolated"),
            sa.Column("status", sa.String(32), nullable=False, server_default="ready"),
            sa.Column("workspace_path", sa.Text(), nullable=True),
            sa.Column("pinned_commit_sha", sa.String(40), nullable=True),
            sa.Column("branch", sa.String(128), nullable=True),
            sa.Column("last_error", sa.Text(), nullable=True),
            sa.Column("last_heartbeat_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        _create_index_safe("sandbox_runtimes", "ix_sandbox_runtimes_session_id", ["session_id"])
        _create_index_safe("sandbox_runtimes", "ix_sandbox_runtimes_workspace_id", ["workspace_id"])
        _create_index_safe("sandbox_runtimes", "ix_sandbox_runtimes_repo_id", ["repo_id"])
        _create_index_safe("sandbox_runtimes", "ix_sandbox_runtimes_sandbox_id", ["sandbox_id"])
        _create_index_safe("sandbox_runtimes", "ix_sandbox_runtimes_status", ["status"])

    if "terminal_sessions" not in tables:
        op.create_table(
            "terminal_sessions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.String(36), nullable=False),
            sa.Column(
                "session_id",
                sa.String(36),
                sa.ForeignKey("sessions.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("repo_id", sa.String(36), nullable=True),
            sa.Column("user_id", sa.String(36), nullable=False),
            sa.Column("sandbox_id", sa.String(100), nullable=False),
            sa.Column("status", sa.String(32), nullable=False, server_default="active"),
            sa.Column("shell", sa.String(100), nullable=False, server_default="sh"),
            sa.Column("cwd", sa.String(255), nullable=False, server_default="/workspace"),
            sa.Column("cols", sa.Integer(), nullable=False, server_default="120"),
            sa.Column("rows", sa.Integer(), nullable=False, server_default="32"),
            sa.Column("exit_code", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("closed_at", sa.DateTime(), nullable=True),
        )
        _create_index_safe("terminal_sessions", "ix_terminal_sessions_workspace_id", ["workspace_id"])
        _create_index_safe("terminal_sessions", "ix_terminal_sessions_session_id", ["session_id"])
        _create_index_safe("terminal_sessions", "ix_terminal_sessions_repo_id", ["repo_id"])
        _create_index_safe("terminal_sessions", "ix_terminal_sessions_user_id", ["user_id"])
        _create_index_safe("terminal_sessions", "ix_terminal_sessions_sandbox_id", ["sandbox_id"])
        _create_index_safe("terminal_sessions", "ix_terminal_sessions_status", ["status"])


def downgrade() -> None:
    tables = _tables()
    for tbl in ("terminal_sessions", "sandbox_runtimes"):
        if tbl in tables:
            op.drop_table(tbl)

    if "provider_credentials" in tables:
        cols = _columns("provider_credentials")
        with op.batch_alter_table("provider_credentials") as batch:
            for col in ("last_test_message", "last_test_ok", "last_tested_at", "extra_config_json"):
                if col in cols:
                    batch.drop_column(col)
