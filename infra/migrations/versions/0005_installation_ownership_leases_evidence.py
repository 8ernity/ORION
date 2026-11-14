"""Installation ownership proof, durable run leases, retrievable evidence.

Revision ID: 0005_install_ownership
Revises: 0004_run_evidence
Create Date: 2026-11-14 10:00:00.000000

Idempotent: safe for databases bootstrapped with ``Base.metadata.create_all`` and
for databases upgraded from 0001/0002/0003/0004.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_install_ownership"
down_revision: str | Sequence[str] | None = "0004_run_evidence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    tables = _tables()

    if "installations" in tables:
        existing = _columns("installations")
        with op.batch_alter_table("installations") as batch_op:
            if "verified_at" not in existing:
                batch_op.add_column(sa.Column("verified_at", sa.DateTime(), nullable=True))
            if "verified_by_user_id" not in existing:
                batch_op.add_column(sa.Column("verified_by_user_id", sa.String(length=36), nullable=True))

    if "artifacts" in tables:
        existing = _columns("artifacts")
        with op.batch_alter_table("artifacts") as batch_op:
            if "content_encrypted" not in existing:
                batch_op.add_column(sa.Column("content_encrypted", sa.Text(), nullable=True))

    if "installation_setup_states" not in tables:
        op.create_table(
            "installation_setup_states",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("state", sa.String(length=128), nullable=False, unique=True),
            sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
            sa.Column(
                "workspace_id",
                sa.String(length=36),
                sa.ForeignKey("workspaces.id"),
                nullable=False,
            ),
            sa.Column("expected_account_login", sa.String(length=255), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("consumed_at", sa.DateTime(), nullable=True),
            sa.Column("consumed_installation_id", sa.BigInteger(), nullable=True),
        )
        op.create_index(
            "ix_installation_setup_states_state",
            "installation_setup_states",
            ["state"],
            unique=True,
        )
        op.create_index("ix_installation_setup_states_user_id", "installation_setup_states", ["user_id"])

    if "run_leases" not in tables:
        op.create_table(
            "run_leases",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("task_id", sa.String(length=36), sa.ForeignKey("tasks.id"), nullable=False),
            sa.Column("run_id", sa.String(length=36), sa.ForeignKey("runs.id"), nullable=False),
            sa.Column("attempt", sa.Integer(), nullable=False),
            sa.Column("owner", sa.String(length=255), nullable=False),
            sa.Column("acquired_at", sa.DateTime(), nullable=False),
            sa.Column("heartbeat_at", sa.DateTime(), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("released_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("task_id", "run_id", "attempt", name="uq_run_lease_attempt"),
        )
        op.create_index("ix_run_leases_task_id", "run_leases", ["task_id"])
        op.create_index("ix_run_leases_run_id", "run_leases", ["run_id"])
        op.create_index("ix_run_leases_expires_at", "run_leases", ["expires_at"])


def downgrade() -> None:
    tables = _tables()
    if "run_leases" in tables:
        op.drop_table("run_leases")
    if "installation_setup_states" in tables:
        op.drop_table("installation_setup_states")
    if "artifacts" in tables:
        existing = _columns("artifacts")
        with op.batch_alter_table("artifacts") as batch_op:
            if "content_encrypted" in existing:
                batch_op.drop_column("content_encrypted")
    if "installations" in tables:
        existing = _columns("installations")
        with op.batch_alter_table("installations") as batch_op:
            if "verified_by_user_id" in existing:
                batch_op.drop_column("verified_by_user_id")
            if "verified_at" in existing:
                batch_op.drop_column("verified_at")
