"""add reward claim audit fields

Revision ID: 6e91b2c4a7d3
Revises: d7a4c91e2b60
Create Date: 2026-11-16
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "6e91b2c4a7d3"
down_revision: Union[str, Sequence[str], None] = "d7a4c91e2b60"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "reward_claims",
        sa.Column("approved_by", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "reward_claims",
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "reward_claims",
        sa.Column("fulfilled_by", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "reward_claims",
        sa.Column("rejected_by", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "reward_claims",
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "reward_claims",
        sa.Column("rejection_reason", sa.Text(), nullable=True),
    )

    op.create_foreign_key(
        "fk_reward_claims_approved_by_admin_users",
        "reward_claims",
        "admin_users",
        ["approved_by"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_reward_claims_fulfilled_by_admin_users",
        "reward_claims",
        "admin_users",
        ["fulfilled_by"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_reward_claims_rejected_by_admin_users",
        "reward_claims",
        "admin_users",
        ["rejected_by"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_reward_claims_rejected_by_admin_users",
        "reward_claims",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_reward_claims_fulfilled_by_admin_users",
        "reward_claims",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_reward_claims_approved_by_admin_users",
        "reward_claims",
        type_="foreignkey",
    )

    op.drop_column("reward_claims", "rejection_reason")
    op.drop_column("reward_claims", "rejected_at")
    op.drop_column("reward_claims", "rejected_by")
    op.drop_column("reward_claims", "fulfilled_by")
    op.drop_column("reward_claims", "approved_at")
    op.drop_column("reward_claims", "approved_by")
