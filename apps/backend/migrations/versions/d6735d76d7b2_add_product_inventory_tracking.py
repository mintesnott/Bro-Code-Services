"""add product inventory tracking

Revision ID: d6735d76d7b2
Revises: f4b8c2d91a60
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d6735d76d7b2"
down_revision: Union[str, Sequence[str], None] = "f4b8c2d91a60"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Existing orders remain outside inventory management.
    op.add_column(
        "orders",
        sa.Column(
            "inventory_status",
            sa.Enum(
                "NOT_APPLICABLE",
                "RESERVED",
                "COMMITTED",
                "RELEASED",
                name="inventorystatus",
                native_enum=False,
                length=20,
            ),
            server_default=sa.text("'NOT_APPLICABLE'"),
            nullable=False,
        ),
    )

    # Existing products begin with zero tracked stock.
    op.add_column(
        "products",
        sa.Column(
            "stock_quantity",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )
    op.add_column(
        "products",
        sa.Column(
            "reserved_quantity",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
    )

    # Database-level safeguards against invalid inventory states.
    op.create_check_constraint(
        "ck_products_stock_quantity_nonnegative",
        "products",
        "stock_quantity >= 0",
    )
    op.create_check_constraint(
        "ck_products_reserved_quantity_nonnegative",
        "products",
        "reserved_quantity >= 0",
    )
    op.create_check_constraint(
        "ck_products_reserved_not_above_stock",
        "products",
        "reserved_quantity <= stock_quantity",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_products_reserved_not_above_stock",
        "products",
        type_="check",
    )
    op.drop_constraint(
        "ck_products_reserved_quantity_nonnegative",
        "products",
        type_="check",
    )
    op.drop_constraint(
        "ck_products_stock_quantity_nonnegative",
        "products",
        type_="check",
    )

    op.drop_column("products", "reserved_quantity")
    op.drop_column("products", "stock_quantity")
    op.drop_column("orders", "inventory_status")
