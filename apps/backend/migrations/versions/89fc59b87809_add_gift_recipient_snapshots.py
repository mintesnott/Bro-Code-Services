"""add gift recipient snapshots

Revision ID: 89fc59b87809
Revises: c9f1a6b2d840
Create Date: 2026-12-01 14:05:16.137363

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '89fc59b87809'
down_revision: str | Sequence[str] | None = 'c9f1a6b2d840'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "cart_items",
        sa.Column(
            "is_gift",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "cart_items",
        sa.Column("recipient_data", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column(
        "order_items",
        sa.Column(
            "is_gift",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "order_items",
        sa.Column(
            "recipient_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("order_items", "recipient_snapshot")
    op.drop_column("order_items", "is_gift")
    op.drop_column("cart_items", "recipient_data")
    op.drop_column("cart_items", "is_gift")
