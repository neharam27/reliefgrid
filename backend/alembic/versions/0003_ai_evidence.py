"""keep what the AI quoted from a message, and which geocoder placed it

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column("help_requests", sa.Column("ai_evidence", JSONB))
    op.add_column("help_requests", sa.Column("geocode_source", sa.Text()))


def downgrade() -> None:
    op.drop_column("help_requests", "geocode_source")
    op.drop_column("help_requests", "ai_evidence")
