"""add product snapshot to notification events

Revision ID: d2e7a91c4b60
Revises: c94f1a7e2b63
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d2e7a91c4b60"
down_revision: Union[str, Sequence[str], None] = "c94f1a7e2b63"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "product_notification_events",
        sa.Column(
            "product_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("product_notification_events", "product_snapshot")
