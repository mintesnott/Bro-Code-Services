"""allow rejected referral claim reissuance

Revision ID: f4b8c2d91a60
Revises: 6e91b2c4a7d3
Create Date: 2026-11-16
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f4b8c2d91a60"
down_revision: Union[str, Sequence[str], None] = "6e91b2c4a7d3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint(
        "uq_reward_claim_campaign_customer",
        "reward_claims",
        type_="unique",
    )

    op.create_index(
        "uq_reward_claim_campaign_customer_active",
        "reward_claims",
        ["campaign_id", "customer_id"],
        unique=True,
        postgresql_where=sa.text(
            "status IN ('RESERVED', 'APPROVED', 'REDEEMED', 'FULFILLED')"
        ),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_reward_claim_campaign_customer_active",
        table_name="reward_claims",
    )

    op.create_unique_constraint(
        "uq_reward_claim_campaign_customer",
        "reward_claims",
        ["campaign_id", "customer_id"],
    )
