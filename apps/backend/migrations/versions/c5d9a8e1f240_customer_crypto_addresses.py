"""add customer crypto address fields

Revision ID: c5d9a8e1f240
Revises: b8d4e2a91c60
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "c5d9a8e1f240"
down_revision: str | Sequence[str] | None = "b8d4e2a91c60"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("customers", sa.Column("bep20_address", sa.String(length=42), nullable=True))
    op.add_column("customers", sa.Column("polygon_address", sa.String(length=42), nullable=True))


def downgrade() -> None:
    op.drop_column("customers", "polygon_address")
    op.drop_column("customers", "bep20_address")
