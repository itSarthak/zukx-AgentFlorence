"""Record each graph node a branch enters, and where a re-run branch was taken from."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("branch", sa.Column("fork", postgresql.JSONB(), nullable=True))
    op.create_table(
        "node_run",
        sa.Column("id", sa.String(32), nullable=False),
        sa.Column("branch_id", sa.String(32), nullable=False),
        sa.Column("node", sa.Text(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("error", postgresql.JSONB(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_node_run"),
        sa.ForeignKeyConstraint(
            ["branch_id"], ["branch.id"], name="fk_node_run_branch_id_branch", ondelete="CASCADE"
        ),
        sa.UniqueConstraint(
            "branch_id", "node", "ordinal", name="uq_node_run_branch_id_node_ordinal"
        ),
    )
    op.create_index("ix_node_run_branch_id", "node_run", ["branch_id"])


def downgrade() -> None:
    op.drop_table("node_run")
    op.drop_column("branch", "fork")
