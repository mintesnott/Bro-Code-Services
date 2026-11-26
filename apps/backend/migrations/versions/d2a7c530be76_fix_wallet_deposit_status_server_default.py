"""fix wallet deposit status server default

Revision ID: d2a7c530be76
Revises: 5755f742876e
Create Date: 2026-11-25 02:07:14.202961

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd2a7c530be76'
down_revision: Union[str, Sequence[str], None] = '5755f742876e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column(
        'wallet_deposits', 'status',
        existing_type=sa.String(length=20),
        server_default='PENDING',
        existing_nullable=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column(
        'wallet_deposits', 'status',
        existing_type=sa.String(length=20),
        server_default='pending',
        existing_nullable=False,
    )
