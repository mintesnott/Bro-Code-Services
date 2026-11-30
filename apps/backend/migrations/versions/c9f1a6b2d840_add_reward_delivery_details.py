"""add admin-entered reward delivery details

Revision ID: c9f1a6b2d840
Revises: a8c4e21d9f60
Create Date: 2026-11-30

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c9f1a6b2d840"
down_revision: str | Sequence[str] | None = "a8c4e21d9f60"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "reward_deliveries",
        sa.Column(
            "delivery_details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("reward_deliveries", "delivery_details")
