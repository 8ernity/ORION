"""Persist genuine verification evidence and delivery results on runs.

Revision ID: 0004_run_evidence
Revises: 0003_auth_automation
Create Date: 2026-11-13 15:10:00.000000

Idempotent: safe for databases bootstrapped with ``Base.metadata.create_all`` and
for databases upgraded from 0001/0002/0003.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_run_evidence"
down_revision: str | Sequence[str] | None = "0003_auth_automation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    if "runs" not in set(sa.inspect(op.get_bind()).get_table_names()):
        return

    existing = _columns("runs")
    with op.batch_alter_table("runs") as batch_op:
        if "checks_json" not in existing:
            batch_op.add_column(
                sa.Column(
                    "checks_json",
                    sa.JSON(),
                    nullable=False,
                    server_default=sa.text("'[]'"),
                )
            )
        if "result_json" not in existing:
            batch_op.add_column(
                sa.Column(
                    "result_json",
                    sa.JSON(),
                    nullable=False,
                    server_default=sa.text("'{}'"),
                )
            )


def downgrade() -> None:
    if "runs" not in set(sa.inspect(op.get_bind()).get_table_names()):
        return
    existing = _columns("runs")
    with op.batch_alter_table("runs") as batch_op:
        for name in ("result_json", "checks_json"):
            if name in existing:
                batch_op.drop_column(name)
