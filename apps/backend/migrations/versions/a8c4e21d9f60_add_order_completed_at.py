"""add persisted order completion timestamp

Revision ID: a8c4e21d9f60
Revises: 7bc23b39d116
Create Date: 2026-11-27

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a8c4e21d9f60"
down_revision: Union[str, Sequence[str], None] = "7bc23b39d116"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("orders", "completed_at")
