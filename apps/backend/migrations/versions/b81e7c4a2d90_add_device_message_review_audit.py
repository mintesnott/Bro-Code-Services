"""add device message review audit fields

Revision ID: b81e7c4a2d90
Revises: 16c166644a01
Create Date: 2026-11-19
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b81e7c4a2d90"
down_revision: Union[str, Sequence[str], None] = "16c166644a01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "device_messages",
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "device_messages",
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_device_messages_reviewed_by_admin_users",
        "device_messages",
        "admin_users",
        ["reviewed_by"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_device_messages_reviewed_by_admin_users",
        "device_messages",
        type_="foreignkey",
    )
    op.drop_column("device_messages", "reviewed_at")
    op.drop_column("device_messages", "reviewed_by")
