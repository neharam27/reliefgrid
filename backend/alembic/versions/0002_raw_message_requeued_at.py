"""track when the sweeper last re-enqueued a message

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column("raw_messages", sa.Column("requeued_at", sa.TIMESTAMP(timezone=True)))


def downgrade() -> None:
    op.drop_column("raw_messages", "requeued_at")
