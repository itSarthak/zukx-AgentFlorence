"""Identify frozen narration by approval so a crash after settlement does not create a new take."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing takes predate the link and retain their original immutable artifacts.
    op.add_column("narration", sa.Column("approval_pause_id", sa.String(32), nullable=True))
    op.create_foreign_key(
        "fk_narration_approval_pause_id_pause",
        "narration",
        "pause",
        ["approval_pause_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "uq_narration_approval_pause_id", "narration", ["approval_pause_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_narration_approval_pause_id", "narration", type_="unique")
    op.drop_constraint("fk_narration_approval_pause_id_pause", "narration", type_="foreignkey")
    op.drop_column("narration", "approval_pause_id")
