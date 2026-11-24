"""Add user, workspace, notification, shortcut, device, and export tables for the Settings system.

Revision ID: 0011_settings_system
Revises: 0010_session_source_binding
Create Date: 2026-11-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_settings_system"
down_revision: str | Sequence[str] | None = "0010_session_source_binding"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _create_index_safe(table: str, name: str, columns: list[str]) -> None:
    existing = {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table)}
    if name not in existing:
        op.create_index(name, table, columns)


def upgrade() -> None:
    tables = _tables()

    if "audit_events" in tables:
        with op.batch_alter_table("audit_events") as batch:
            batch.alter_column("workspace_id", existing_type=sa.String(36), nullable=True)
            batch.alter_column("repo_id", existing_type=sa.String(36), nullable=True)

    if "user_preferences" not in tables:
        op.create_table(
            "user_preferences",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True),
            sa.Column("preferences_json", sa.JSON(), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        _create_index_safe("user_preferences", "ix_user_preferences_user_id", ["user_id"])

    if "workspace_preferences" not in tables:
        op.create_table(
            "workspace_preferences",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, unique=True),
            sa.Column("preferences_json", sa.JSON(), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("updated_by", sa.String(36), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        _create_index_safe("workspace_preferences", "ix_workspace_preferences_workspace_id", ["workspace_id"])

    if "notification_preferences" not in tables:
        op.create_table(
            "notification_preferences",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True),
            sa.Column("preferences_json", sa.JSON(), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        _create_index_safe("notification_preferences", "ix_notification_preferences_user_id", ["user_id"])

    if "notification_records" not in tables:
        op.create_table(
            "notification_records",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("workspace_id", sa.String(36), nullable=True),
            sa.Column("repo_id", sa.String(36), nullable=True),
            sa.Column("event_type", sa.String(100), nullable=False),
            sa.Column("severity", sa.String(20), nullable=False, server_default="info"),
            sa.Column("title", sa.String(255), nullable=False),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("source_ref", sa.String(255), nullable=True),
            sa.Column("metadata_json", sa.JSON(), nullable=False),
            sa.Column("is_read", sa.Boolean(), nullable=False, server_default="0"),
            sa.Column("read_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        _create_index_safe("notification_records", "ix_notification_records_user_id", ["user_id"])
        _create_index_safe("notification_records", "ix_notification_records_is_read", ["is_read"])
        _create_index_safe("notification_records", "ix_notification_records_created_at", ["created_at"])

    if "keyboard_shortcut_preferences" not in tables:
        op.create_table(
            "keyboard_shortcut_preferences",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True),
            sa.Column("bindings_json", sa.JSON(), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        )
        _create_index_safe("keyboard_shortcut_preferences", "ix_keyboard_shortcut_preferences_user_id", ["user_id"])

    if "device_registrations" not in tables:
        op.create_table(
            "device_registrations",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("device_id", sa.String(128), nullable=False),
            sa.Column("device_name", sa.String(255), nullable=False),
            sa.Column("platform", sa.String(64), nullable=False),
            sa.Column("app_version", sa.String(64), nullable=False, server_default="0.3.0"),
            sa.Column("preferences_json", sa.JSON(), nullable=False),
            sa.Column("last_seen_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("user_id", "device_id", name="uq_user_device"),
        )
        _create_index_safe("device_registrations", "ix_device_registrations_user_id", ["user_id"])
        _create_index_safe("device_registrations", "ix_device_registrations_device_id", ["device_id"])

    if "data_export_jobs" not in tables:
        op.create_table(
            "data_export_jobs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("workspace_id", sa.String(36), nullable=True),
            sa.Column("kind", sa.String(50), nullable=False),
            sa.Column("status", sa.String(32), nullable=False, server_default="completed"),
            sa.Column("sha256", sa.String(64), nullable=False),
            sa.Column("content_text", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
        )
        _create_index_safe("data_export_jobs", "ix_data_export_jobs_user_id", ["user_id"])


def downgrade() -> None:
    tables = _tables()
    for tbl in (
        "data_export_jobs",
        "device_registrations",
        "keyboard_shortcut_preferences",
        "notification_records",
        "notification_preferences",
        "workspace_preferences",
        "user_preferences",
    ):
        if tbl in tables:
            op.drop_table(tbl)

    if "audit_events" in tables:
        # Leave nullable if rows with NULL repo_id/workspace_id exist during downgrade safety;
        # otherwise restore NOT NULL.
        bind = op.get_bind()
        null_count = bind.execute(
            sa.text("SELECT COUNT(*) FROM audit_events WHERE workspace_id IS NULL OR repo_id IS NULL")
        ).scalar()
        if not null_count:
            with op.batch_alter_table("audit_events") as batch:
                batch.alter_column("workspace_id", existing_type=sa.String(36), nullable=False)
                batch.alter_column("repo_id", existing_type=sa.String(36), nullable=False)
