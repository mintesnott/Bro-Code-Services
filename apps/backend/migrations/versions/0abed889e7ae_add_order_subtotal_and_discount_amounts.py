"""add order subtotal and discount amounts

Revision ID: 0abed889e7ae
Revises: ea315c30eb45
Create Date: 2026-11-16 01:25:33.114449

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0abed889e7ae'
down_revision: Union[str, Sequence[str], None] = 'ea315c30eb45'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add order amount breakdown and preserve existing orders."""
    op.add_column(
        "orders",
        sa.Column("subtotal_amount", sa.Numeric(precision=12, scale=2), nullable=True),
    )
    op.add_column(
        "orders",
        sa.Column("discount_amount", sa.Numeric(precision=12, scale=2), nullable=True),
    )

    op.execute(
        "UPDATE orders "
        "SET subtotal_amount = total_amount, discount_amount = 0.00"
    )

    op.alter_column("orders", "subtotal_amount", nullable=False)
    op.alter_column("orders", "discount_amount", nullable=False)


def downgrade() -> None:
    """Remove order amount breakdown."""
    op.drop_column("orders", "discount_amount")
    op.drop_column("orders", "subtotal_amount")
