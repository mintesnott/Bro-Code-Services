"""add telegram dashboard account linking

Revision ID: a7c91f2d6e40
Revises: 0d45ecdf3040
Create Date: 2026-11-14
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a7c91f2d6e40"
down_revision: Union[str, Sequence[str], None] = "0d45ecdf3040"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "admin_users",
        sa.Column("telegram_id", sa.BigInteger(), nullable=True),
    )
    op.create_unique_constraint(
        "uq_admin_users_telegram_id",
        "admin_users",
        ["telegram_id"],
    )

    op.create_table(
        "telegram_link_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("admin_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["admin_id"],
            ["admin_users.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index(
        "ix_telegram_link_tokens_admin_id",
        "telegram_link_tokens",
        ["admin_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_telegram_link_tokens_admin_id",
        table_name="telegram_link_tokens",
    )
    op.drop_table("telegram_link_tokens")
    op.drop_constraint(
        "uq_admin_users_telegram_id",
        "admin_users",
        type_="unique",
    )
    op.drop_column("admin_users", "telegram_id")
