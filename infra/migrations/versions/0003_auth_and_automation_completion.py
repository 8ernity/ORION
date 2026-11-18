"""Complete auth sessions, OAuth state, automation controls, and outbox reliability.

Revision ID: 0003_auth_automation
Revises: 0002_autonomy
Create Date: 2026-11-13 13:00:00.000000

This migration is intentionally idempotent: it can be applied to databases that
were bootstrapped with ``Base.metadata.create_all`` (which already contains some
of these columns/tables) as well as to databases upgraded from 0001/0002.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_auth_automation"
down_revision: str | Sequence[str] | None = "0002_autonomy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _indexes(table: str) -> set[str]:
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table)}


def _add_columns(table: str, columns: list[sa.Column]) -> None:
    existing = _columns(table)
    missing = [c for c in columns if c.name not in existing]
    if not missing:
        return
    with op.batch_alter_table(table) as batch_op:
        for column in missing:
            batch_op.add_column(column)


def _create_index(table: str, name: str, columns: list[str]) -> None:
    if name in _indexes(table):
        return
    op.create_index(name, table, columns)


def upgrade() -> None:
    tables = _tables()

    # ------------------------------------------------------------------
    # 1. Auth sessions and single-use OAuth state.
    # ------------------------------------------------------------------
    if "auth_sessions" not in tables:
        op.create_table(
            "auth_sessions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("method", sa.String(50), nullable=False, server_default="oauth"),
            sa.Column("user_agent", sa.String(500), nullable=True),
            sa.Column("ip_address", sa.String(64), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("last_seen_at", sa.DateTime(), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("revoked_at", sa.DateTime(), nullable=True),
        )
        _create_index("auth_sessions", "ix_auth_sessions_user_id", ["user_id"])
        _create_index("auth_sessions", "ix_auth_sessions_expires_at", ["expires_at"])

    if "oauth_states" not in tables:
        op.create_table(
            "oauth_states",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("state", sa.String(255), nullable=False, unique=True),
            sa.Column("code_verifier", sa.String(255), nullable=False),
            sa.Column("redirect_uri", sa.String(500), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("consumed_at", sa.DateTime(), nullable=True),
        )
        _create_index("oauth_states", "ix_oauth_states_state", ["state"])

    # ------------------------------------------------------------------
    # 2. Interactive workspace tables (missing from 0001).
    # ------------------------------------------------------------------
    tables = _tables()
    if "sessions" not in tables:
        op.create_table(
            "sessions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.String(36), nullable=False),
            sa.Column("repo_id", sa.String(36), nullable=True),
            sa.Column("user_id", sa.String(36), nullable=True),
            sa.Column("title", sa.String(255), nullable=False, server_default="New Session"),
            sa.Column("model", sa.String(100), nullable=False, server_default="claude-3-5-sonnet-latest"),
            sa.Column("mode", sa.String(50), nullable=False, server_default="autonomous"),
            sa.Column("permission_profile", sa.String(50), nullable=False, server_default="standard"),
            sa.Column("status", sa.String(50), nullable=False, server_default="active"),
            sa.Column("sandbox_id", sa.String(100), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
        )
        _create_index("sessions", "ix_sessions_workspace_id", ["workspace_id"])
        _create_index("sessions", "ix_sessions_repo_id", ["repo_id"])
        _create_index("sessions", "ix_sessions_status", ["status"])

    if "messages" not in tables:
        op.create_table(
            "messages",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "session_id",
                sa.String(36),
                sa.ForeignKey("sessions.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("role", sa.String(50), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("reasoning_content", sa.Text(), nullable=True),
            sa.Column("tool_call_json", sa.JSON(), nullable=True),
            sa.Column("verification_json", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        _create_index("messages", "ix_messages_session_id", ["session_id"])
        _create_index("messages", "ix_messages_created_at", ["created_at"])

    if "terminal_commands" not in tables:
        op.create_table(
            "terminal_commands",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("session_id", sa.String(36), nullable=False),
            sa.Column("command", sa.Text(), nullable=False),
            sa.Column("exit_code", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("stdout", sa.Text(), nullable=True),
            sa.Column("stderr", sa.Text(), nullable=True),
            sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
        _create_index("terminal_commands", "ix_terminal_commands_session_id", ["session_id"])
        _create_index("terminal_commands", "ix_terminal_commands_created_at", ["created_at"])

    if "provider_credentials" not in tables:
        op.create_table(
            "provider_credentials",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=True),
            sa.Column("provider", sa.String(50), nullable=False),
            sa.Column("encrypted_key", sa.Text(), nullable=False),
            sa.Column("base_url", sa.String(255), nullable=True),
            sa.Column("account_id", sa.String(100), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.UniqueConstraint("workspace_id", "provider", name="uq_workspace_provider"),
        )
        _create_index("provider_credentials", "ix_provider_credentials_workspace_id", ["workspace_id"])
        _create_index("provider_credentials", "ix_provider_credentials_provider", ["provider"])

    # ------------------------------------------------------------------
    # 3. Repository automation controls.
    # ------------------------------------------------------------------
    tables = _tables()
    if "repositories" in tables:
        _add_columns(
            "repositories",
            [
                sa.Column("enable_diagnosis", sa.Boolean(), nullable=False, server_default=sa.true()),
                sa.Column("enable_repair", sa.Boolean(), nullable=False, server_default=sa.true()),
                sa.Column("require_approval", sa.Boolean(), nullable=False, server_default=sa.true()),
                sa.Column("model_name", sa.String(100), nullable=True),
                sa.Column("max_runtime_minutes", sa.Integer(), nullable=False, server_default="45"),
                sa.Column("max_cost_usd", sa.Float(), nullable=False, server_default="5.0"),
                sa.Column("max_repair_attempts", sa.Integer(), nullable=False, server_default="3"),
                sa.Column("allowed_workflows_json", sa.JSON(), nullable=True),
                sa.Column("allowed_branches_json", sa.JSON(), nullable=True),
            ],
        )

    # ------------------------------------------------------------------
    # 4. Run failure context captured from GitHub.
    # ------------------------------------------------------------------
    tables = _tables()
    if "runs" in tables:
        _add_columns(
            "runs",
            [
                sa.Column("github_run_id", sa.BigInteger(), nullable=True),
                sa.Column("head_branch", sa.String(255), nullable=True),
                sa.Column("workflow_name", sa.String(255), nullable=True),
                sa.Column(
                    "failure_context_json",
                    sa.JSON(),
                    nullable=False,
                    server_default=sa.text("'{}'"),
                ),
            ],
        )

    # ------------------------------------------------------------------
    # 5. Outbox claim/backoff columns.
    # ------------------------------------------------------------------
    tables = _tables()
    if "outbox_events" in tables:
        _add_columns(
            "outbox_events",
            [
                sa.Column("available_at", sa.DateTime(), nullable=True),
                sa.Column("locked_at", sa.DateTime(), nullable=True),
                sa.Column("locked_by", sa.String(100), nullable=True),
            ],
        )
        # Backfill available_at for pre-existing pending events.
        op.execute("UPDATE outbox_events SET available_at = created_at WHERE available_at IS NULL")
        _create_index("outbox_events", "ix_outbox_events_available_at", ["available_at"])
        _create_index("outbox_events", "ix_outbox_events_locked_at", ["locked_at"])


def downgrade() -> None:
    tables = _tables()
    if "outbox_events" in tables:
        indexes = {index["name"] for index in sa.inspect(op.get_bind()).get_indexes("outbox_events")}
        with op.batch_alter_table("outbox_events") as batch_op:
            for name in ("ix_outbox_events_available_at", "ix_outbox_events_locked_at"):
                if name in indexes:
                    batch_op.drop_index(name)
            for name in ("locked_by", "locked_at", "available_at"):
                if name in _columns("outbox_events"):
                    batch_op.drop_column(name)

    if "runs" in tables:
        with op.batch_alter_table("runs") as batch_op:
            for name in ("failure_context_json", "workflow_name", "head_branch", "github_run_id"):
                if name in _columns("runs"):
                    batch_op.drop_column(name)

    if "repositories" in tables:
        with op.batch_alter_table("repositories") as batch_op:
            for name in (
                "allowed_branches_json",
                "allowed_workflows_json",
                "max_repair_attempts",
                "max_cost_usd",
                "max_runtime_minutes",
                "model_name",
                "require_approval",
                "enable_repair",
                "enable_diagnosis",
            ):
                if name in _columns("repositories"):
                    batch_op.drop_column(name)

    for table in (
        "terminal_commands",
        "messages",
        "sessions",
        "provider_credentials",
        "oauth_states",
        "auth_sessions",
    ):
        if table in _tables():
            op.drop_table(table)
