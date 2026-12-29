"""add mobile card pricing and order snapshots

Revision ID: b8d4e2a91c60
Revises: a7c91e4d2b60
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "b8d4e2a91c60"
down_revision: str | Sequence[str] | None = "a7c91e4d2b60"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "products",
        sa.Column("pricing_mode", sa.String(length=20), server_default="fixed", nullable=False),
    )
    op.add_column(
        "products",
        sa.Column("discount_percent", sa.Numeric(5, 2), server_default="20.00", nullable=False),
    )
    op.create_check_constraint(
        "ck_products_pricing_mode",
        "products",
        "pricing_mode IN ('fixed', 'mobile_card')",
    )
    op.create_check_constraint(
        "ck_products_discount_percent",
        "products",
        "discount_percent >= 0 AND discount_percent < 100",
    )
    op.add_column("cart_items", sa.Column("face_value", sa.Integer(), nullable=True))
    op.add_column("order_items", sa.Column("face_value", sa.Integer(), nullable=True))
    op.add_column(
        "order_items",
        sa.Column("discount_percent_snapshot", sa.Numeric(5, 2), nullable=True),
    )
    op.add_column(
        "order_items",
        sa.Column("buying_cost_snapshot", sa.Numeric(12, 2), nullable=True),
    )
    op.create_check_constraint(
        "ck_cart_items_face_value_minimum",
        "cart_items",
        "face_value IS NULL OR face_value >= 50",
    )
    op.create_check_constraint(
        "ck_order_items_face_value_minimum",
        "order_items",
        "face_value IS NULL OR face_value >= 50",
    )


def downgrade() -> None:
    op.drop_constraint("ck_order_items_face_value_minimum", "order_items", type_="check")
    op.drop_constraint("ck_cart_items_face_value_minimum", "cart_items", type_="check")
    op.drop_column("order_items", "buying_cost_snapshot")
    op.drop_column("order_items", "discount_percent_snapshot")
    op.drop_column("order_items", "face_value")
    op.drop_column("cart_items", "face_value")
    op.drop_constraint("ck_products_discount_percent", "products", type_="check")
    op.drop_constraint("ck_products_pricing_mode", "products", type_="check")
    op.drop_column("products", "discount_percent")
    op.drop_column("products", "pricing_mode")
