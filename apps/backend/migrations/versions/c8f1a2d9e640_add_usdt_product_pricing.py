"""add USDT product pricing, inventory, cart and order snapshots

Revision ID: c8f1a2d9e640
Revises: c5d9a8e1f240
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "c8f1a2d9e640"
down_revision: str | Sequence[str] | None = "c5d9a8e1f240"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Product pricing: retain existing prices and acquisition costs.
    op.add_column(
        "products",
        sa.Column("usdt_rate", sa.Numeric(18, 6), nullable=True),
    )
    op.alter_column(
        "products",
        "price",
        existing_type=sa.Numeric(12, 2),
        nullable=True,
    )

    # Remove integer defaults before changing the inventory column types.
    # Restore equivalent numeric defaults after the conversion.
    for column_name in ("stock_quantity", "reserved_quantity"):
        op.alter_column(
            "products",
            column_name,
            existing_type=sa.Integer(),
            existing_nullable=False,
            server_default=None,
        )
        op.alter_column(
            "products",
            column_name,
            existing_type=sa.Integer(),
            type_=sa.Numeric(18, 6),
            existing_nullable=False,
        )
        op.alter_column(
            "products",
            column_name,
            existing_type=sa.Numeric(18, 6),
            existing_nullable=False,
            server_default=sa.text("0"),
        )

    op.drop_constraint(
        "ck_products_pricing_mode",
        "products",
        type_="check",
    )
    op.create_check_constraint(
        "ck_products_pricing_mode",
        "products",
        "pricing_mode IN ('fixed', 'mobile_card', 'usdt')",
    )
    op.create_check_constraint(
        "ck_products_pricing_fields_consistent",
        "products",
        "("
        "pricing_mode = 'usdt' "
        "AND price IS NULL "
        "AND usdt_rate IS NOT NULL "
        "AND usdt_rate > 0 "
        "AND cost_price IS NULL "
        "AND currency = 'ETB' "
        "AND discount_percent = 0"
        ") OR ("
        "pricing_mode IN ('fixed', 'mobile_card') "
        "AND price IS NOT NULL "
        "AND usdt_rate IS NULL"
        ")",
    )

    # Cart lines store a USDT amount; quantity remains exactly one.
    op.add_column(
        "cart_items",
        sa.Column("usdt_amount", sa.Numeric(18, 6), nullable=True),
    )
    op.create_check_constraint(
        "ck_cart_items_usdt_amount_valid",
        "cart_items",
        "usdt_amount IS NULL OR "
        "(usdt_amount >= 1 AND quantity = 1 AND face_value IS NULL)",
    )

    # Preserve the exact amount, rate and payable ETB on each order line.
    op.add_column(
        "order_items",
        sa.Column("usdt_amount", sa.Numeric(18, 6), nullable=True),
    )
    op.add_column(
        "order_items",
        sa.Column("usdt_rate_snapshot", sa.Numeric(18, 6), nullable=True),
    )
    op.add_column(
        "order_items",
        sa.Column("payable_etb_snapshot", sa.Numeric(12, 0), nullable=True),
    )
    op.create_check_constraint(
        "ck_order_items_usdt_snapshot_valid",
        "order_items",
        "("
        "usdt_amount IS NULL "
        "AND usdt_rate_snapshot IS NULL "
        "AND payable_etb_snapshot IS NULL"
        ") OR ("
        "usdt_amount IS NOT NULL "
        "AND usdt_amount >= 1 "
        "AND usdt_rate_snapshot IS NOT NULL "
        "AND usdt_rate_snapshot > 0 "
        "AND payable_etb_snapshot IS NOT NULL "
        "AND payable_etb_snapshot >= 1 "
        "AND quantity = 1 "
        "AND face_value IS NULL "
        "AND is_gift = false"
        ")",
    )


def downgrade() -> None:
    bind = op.get_bind()

    # Refuse rollback if it would discard USDT product, cart or order data.
    has_usdt_products = bind.execute(
        sa.text(
            "SELECT EXISTS ("
            "SELECT 1 FROM products "
            "WHERE pricing_mode = 'usdt' "
            "OR usdt_rate IS NOT NULL "
            "OR price IS NULL"
            ")"
        )
    ).scalar_one()

    has_usdt_cart_items = bind.execute(
        sa.text(
            "SELECT EXISTS ("
            "SELECT 1 FROM cart_items WHERE usdt_amount IS NOT NULL"
            ")"
        )
    ).scalar_one()

    has_usdt_order_items = bind.execute(
        sa.text(
            "SELECT EXISTS ("
            "SELECT 1 FROM order_items "
            "WHERE usdt_amount IS NOT NULL "
            "OR usdt_rate_snapshot IS NOT NULL "
            "OR payable_etb_snapshot IS NOT NULL"
            ")"
        )
    ).scalar_one()

    has_fractional_inventory = bind.execute(
        sa.text(
            "SELECT EXISTS ("
            "SELECT 1 FROM products "
            "WHERE stock_quantity <> trunc(stock_quantity) "
            "OR reserved_quantity <> trunc(reserved_quantity)"
            ")"
        )
    ).scalar_one()

    if (
        has_usdt_products
        or has_usdt_cart_items
        or has_usdt_order_items
        or has_fractional_inventory
    ):
        raise RuntimeError(
            "Cannot downgrade USDT migration: USDT product/cart/order data "
            "or fractional inventory exists. Preserve the data before rollback."
        )

    op.drop_constraint(
        "ck_order_items_usdt_snapshot_valid",
        "order_items",
        type_="check",
    )
    op.drop_column("order_items", "payable_etb_snapshot")
    op.drop_column("order_items", "usdt_rate_snapshot")
    op.drop_column("order_items", "usdt_amount")

    op.drop_constraint(
        "ck_cart_items_usdt_amount_valid",
        "cart_items",
        type_="check",
    )
    op.drop_column("cart_items", "usdt_amount")

    op.drop_constraint(
        "ck_products_pricing_fields_consistent",
        "products",
        type_="check",
    )
    op.drop_constraint(
        "ck_products_pricing_mode",
        "products",
        type_="check",
    )
    op.create_check_constraint(
        "ck_products_pricing_mode",
        "products",
        "pricing_mode IN ('fixed', 'mobile_card')",
    )

    op.drop_column("products", "usdt_rate")
    op.alter_column(
        "products",
        "price",
        existing_type=sa.Numeric(12, 2),
        nullable=False,
    )

    # The guard above ensures that converting back to integers is lossless.
    for column_name in ("stock_quantity", "reserved_quantity"):
        op.alter_column(
            "products",
            column_name,
            existing_type=sa.Numeric(18, 6),
            existing_nullable=False,
            server_default=None,
        )
        op.alter_column(
            "products",
            column_name,
            existing_type=sa.Numeric(18, 6),
            type_=sa.Integer(),
            existing_nullable=False,
        )
        op.alter_column(
            "products",
            column_name,
            existing_type=sa.Integer(),
            existing_nullable=False,
            server_default=sa.text("0"),
        )