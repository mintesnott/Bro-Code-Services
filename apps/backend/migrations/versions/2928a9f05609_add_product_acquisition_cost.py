"""add product acquisition cost

Revision ID: 2928a9f05609
Revises: b693be4a0b58
Create Date: 2026-12-19 00:28:16.529735
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '2928a9f05609'
down_revision: Union[str, Sequence[str], None] = 'b693be4a0b58'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'products',
        sa.Column('cost_price', sa.Numeric(12, 2), nullable=True),
    )
    op.execute(
        sa.text('UPDATE products SET cost_price = 4.00')
    )
    op.create_check_constraint(
        'ck_products_cost_price_nonnegative',
        'products',
        'cost_price IS NULL OR cost_price >= 0',
    )


def downgrade() -> None:
    op.drop_constraint(
        'ck_products_cost_price_nonnegative',
        'products',
        type_='check',
    )
    op.drop_column('products', 'cost_price')