"""add product eligibility to referral campaigns

Revision ID: e7b4c91a2d60
Revises: d2e7a91c4b60
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e7b4c91a2d60"
down_revision: Union[str, Sequence[str], None] = "d2e7a91c4b60"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "reward_campaigns",
        sa.Column("minimum_qualifying_order_amount", sa.Numeric(12, 2), nullable=True),
    )
    op.create_table(
        "reward_campaign_products",
        sa.Column("campaign_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["campaign_id"], ["reward_campaigns.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("campaign_id", "product_id"),
    )


def downgrade() -> None:
    op.drop_table("reward_campaign_products")
    op.drop_column("reward_campaigns", "minimum_qualifying_order_amount")
