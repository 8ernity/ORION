"""Persist exact approval proposals and encrypted delivery checkpoints."""

import sqlalchemy as sa
from alembic import op

revision = "0006_exact_delivery"
down_revision = "0005_install_ownership"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table, column in (
        ("runs", sa.Column("delivery_checkpoint_encrypted", sa.Text(), nullable=True)),
        ("tool_actions", sa.Column("proposal_json", sa.JSON(), nullable=False, server_default="{}")),
    ):
        columns = {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}
        if column.name not in columns:
            with op.batch_alter_table(table) as batch:
                batch.add_column(column)


def downgrade() -> None:
    for table, column in (("tool_actions", "proposal_json"), ("runs", "delivery_checkpoint_encrypted")):
        with op.batch_alter_table(table) as batch:
            batch.drop_column(column)
