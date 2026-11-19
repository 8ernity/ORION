"""Add security scans, vulnerability findings, and continuous monitoring configuration.

Revision ID: 0009_security_monitoring
Revises: 0008_oauth_account_binding
Create Date: 2026-11-20
"""

import sqlalchemy as sa
from alembic import op

revision = "0009_security_monitoring"
down_revision = "0008_oauth_account_binding"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Update repositories table with scan tracking fields
    with op.batch_alter_table("repositories") as batch:
        batch.add_column(sa.Column("last_scanned_sha", sa.String(40), nullable=True))
        batch.add_column(sa.Column("last_scanned_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("monitoring_config_json", sa.JSON(), nullable=True))

    # 2. Create security_scans table
    op.create_table(
        "security_scans",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repo_id", sa.String(36), sa.ForeignKey("repositories.id"), nullable=False, index=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False, index=True),
        sa.Column("commit_sha", sa.String(40), nullable=False, index=True),
        sa.Column("branch", sa.String(100), nullable=False, server_default="main"),
        sa.Column("scan_type", sa.String(50), nullable=False, server_default="full"),
        sa.Column("status", sa.String(50), nullable=False, server_default="queued", index=True),
        sa.Column("scanners_executed", sa.JSON(), nullable=True),
        sa.Column("findings_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("critical_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("high_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("medium_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("low_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duration_seconds", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now(), index=True),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
    )

    # 3. Create vulnerability_findings table
    op.create_table(
        "vulnerability_findings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("repo_id", sa.String(36), sa.ForeignKey("repositories.id"), nullable=False, index=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False, index=True),
        sa.Column("scan_id", sa.String(36), sa.ForeignKey("security_scans.id"), nullable=True, index=True),
        sa.Column("commit_sha", sa.String(40), nullable=False, index=True),
        sa.Column("branch", sa.String(100), nullable=False, server_default="main"),
        sa.Column("category", sa.String(50), nullable=False, index=True),
        sa.Column("scanner", sa.String(100), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False, index=True),
        sa.Column("cwe", sa.String(50), nullable=True),
        sa.Column("cve", sa.String(50), nullable=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False, index=True),
        sa.Column("confidence", sa.String(20), nullable=False, server_default="high"),
        sa.Column("file_path", sa.String(500), nullable=False),
        sa.Column("line_start", sa.Integer(), nullable=True),
        sa.Column("line_end", sa.Integer(), nullable=True),
        sa.Column("sanitized_evidence", sa.Text(), nullable=False),
        sa.Column("remediation_guidance", sa.Text(), nullable=False),
        sa.Column("ai_explanation", sa.Text(), nullable=True),
        sa.Column("ai_proposed_patch", sa.Text(), nullable=True),
        sa.Column("status", sa.String(30), nullable=False, server_default="open", index=True),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.Column("resolved_commit_sha", sa.String(40), nullable=True),
        sa.Column("github_alert_id", sa.String(100), nullable=True, index=True),
        sa.Column("github_alert_url", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("vulnerability_findings")
    op.drop_table("security_scans")
    with op.batch_alter_table("repositories") as batch:
        batch.drop_column("monitoring_config_json")
        batch.drop_column("last_scanned_at")
        batch.drop_column("last_scanned_sha")
