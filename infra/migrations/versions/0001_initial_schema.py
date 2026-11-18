"""Initial core schema migration.

Revision ID: 0001_initial
Revises:
Create Date: 2026-11-10 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    existing = set(sa.inspect(op.get_bind()).get_table_names())
    core_tables = {
        "audit_events",
        "repositories",
        "approvals",
        "repo_policies",
        "runs",
        "installations",
        "artifacts",
        "task_events",
        "workspace_members",
        "tool_actions",
        "users",
        "webhook_deliveries",
        "tasks",
        "workspaces",
    }
    if core_tables.issubset(existing):
        return
    if core_tables & existing:
        raise RuntimeError("Partial unversioned schema detected; restore or migrate it explicitly")

    # Users
    op.create_table(
        "users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("github_user_id", sa.BigInteger(), nullable=False, unique=True),
        sa.Column("display_name", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    # Workspaces
    op.create_table(
        "workspaces",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("disabled_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    # Workspace Members
    op.create_table(
        "workspace_members",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("role", sa.String(50), nullable=False, default="viewer"),
        sa.UniqueConstraint("workspace_id", "user_id", name="uq_workspace_member"),
    )

    # Installations
    op.create_table(
        "installations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("github_installation_id", sa.BigInteger(), nullable=False, unique=True),
        sa.Column("active", sa.Boolean(), nullable=False, default=True),
        sa.Column("installed_at", sa.DateTime(), nullable=False),
    )

    # Repositories
    op.create_table(
        "repositories",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("installation_id", sa.String(36), sa.ForeignKey("installations.id"), nullable=False),
        sa.Column("github_repo_id", sa.BigInteger(), nullable=False),
        sa.Column("full_name", sa.String(255), nullable=False),
        sa.Column("default_branch", sa.String(100), nullable=False, default="main"),
        sa.Column("enabled", sa.Boolean(), nullable=False, default=False),
        sa.UniqueConstraint("installation_id", "github_repo_id", name="uq_installation_repo"),
    )

    # Repo Policies
    op.create_table(
        "repo_policies",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repo_id", sa.String(36), sa.ForeignKey("repositories.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, default=1),
        sa.Column("policy_json", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("repo_id", "version", name="uq_repo_policy_version"),
    )

    # Webhook Deliveries
    op.create_table(
        "webhook_deliveries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("github_delivery_id", sa.String(100), nullable=False, unique=True),
        sa.Column("installation_id", sa.BigInteger(), nullable=False),
        sa.Column("event_type", sa.String(100), nullable=False),
        sa.Column("action", sa.String(100), nullable=True),
        sa.Column("payload_digest", sa.String(64), nullable=False),
        sa.Column("received_at", sa.DateTime(), nullable=False),
        sa.Column("task_id", sa.String(36), nullable=True),
    )

    # Tasks
    op.create_table(
        "tasks",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("repo_id", sa.String(36), sa.ForeignKey("repositories.id"), nullable=False),
        sa.Column("workflow_type", sa.String(50), nullable=False),
        sa.Column("source_kind", sa.String(50), nullable=False),
        sa.Column("source_id", sa.String(255), nullable=True),
        sa.Column("semantic_key", sa.String(64), nullable=False),
        sa.Column("objective", sa.Text(), nullable=False),
        sa.Column("status", sa.String(50), nullable=False, default="QUEUED"),
        sa.Column("created_by", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("repo_id", "semantic_key", name="uq_repo_task_semantic_key"),
    )

    # Runs
    op.create_table(
        "runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("task_id", sa.String(36), sa.ForeignKey("tasks.id"), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False, default=1),
        sa.Column("status", sa.String(50), nullable=False, default="PLANNING"),
        sa.Column("base_commit_sha", sa.String(40), nullable=False),
        sa.Column("policy_snapshot_id", sa.String(36), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("budget_json", sa.JSON(), nullable=False),
        sa.Column("cost_usd", sa.Float(), nullable=False, default=0.0),
        sa.UniqueConstraint("task_id", "attempt", name="uq_task_attempt"),
    )

    # Task Events
    op.create_table(
        "task_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("task_id", sa.String(36), sa.ForeignKey("tasks.id"), nullable=False),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("runs.id"), nullable=False),
        sa.Column("event_type", sa.String(100), nullable=False),
        sa.Column("redacted_data_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    # Tool Actions
    op.create_table(
        "tool_actions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("runs.id"), nullable=False),
        sa.Column("action_id", sa.String(36), nullable=False),
        sa.Column("tool", sa.String(100), nullable=False),
        sa.Column("argument_hash", sa.String(64), nullable=False),
        sa.Column("risk_class", sa.String(10), nullable=False),
        sa.Column("policy_decision", sa.String(50), nullable=False),
        sa.Column("external_id", sa.String(255), nullable=True),
        sa.Column("status", sa.String(50), nullable=False, default="planned"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("run_id", "action_id", "argument_hash", name="uq_tool_action_ledger"),
    )

    # Approvals
    op.create_table(
        "approvals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("runs.id"), nullable=False),
        sa.Column("action_id", sa.String(36), nullable=False),
        sa.Column("argument_hash", sa.String(64), nullable=False),
        sa.Column("required_role", sa.String(50), nullable=False, default="maintainer"),
        sa.Column("status", sa.String(50), nullable=False, default="pending"),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("decided_by", sa.String(255), nullable=True),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
    )

    # Artifacts
    op.create_table(
        "artifacts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("repo_id", sa.String(36), sa.ForeignKey("repositories.id"), nullable=False),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("runs.id"), nullable=False),
        sa.Column("kind", sa.String(50), nullable=False),
        sa.Column("storage_key", sa.String(500), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("redaction_level", sa.String(50), nullable=False, default="standard"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
    )

    # Audit Events
    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("repo_id", sa.String(36), sa.ForeignKey("repositories.id"), nullable=False),
        sa.Column("run_id", sa.String(36), nullable=True),
        sa.Column("actor_type", sa.String(50), nullable=False),
        sa.Column("actor_id", sa.String(255), nullable=False),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("decision", sa.String(50), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("audit_events")
    op.drop_table("artifacts")
    op.drop_table("approvals")
    op.drop_table("tool_actions")
    op.drop_table("task_events")
    op.drop_table("runs")
    op.drop_table("tasks")
    op.drop_table("webhook_deliveries")
    op.drop_table("repo_policies")
    op.drop_table("repositories")
    op.drop_table("installations")
    op.drop_table("workspace_members")
    op.drop_table("workspaces")
    op.drop_table("users")
