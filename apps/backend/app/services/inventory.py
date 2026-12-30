from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Order, OrderItem, Product
from app.models.order import InventoryStatus
from app.services.product_notifications import (
    BACK_IN_STOCK,
    record_product_notification_event,
)


async def _order_quantities(db: AsyncSession, order: Order) -> dict:
    """Aggregate stock units: quantity normally, face value for Mobile Cards, USDT amount for USDT."""
    result = await db.execute(
        select(
            OrderItem.product_id,
            Product.pricing_mode,
            OrderItem.quantity,
            OrderItem.face_value,
            OrderItem.usdt_amount,
        )
        .join(Product, Product.id == OrderItem.product_id)
        .where(
            OrderItem.order_id == order.id,
            OrderItem.product_id.is_not(None),
        )
    )

    quantities: dict = {}
    for product_id, pricing_mode, item_quantity, face_value, usdt_amount in result.all():
        if pricing_mode == "mobile_card":
            if face_value is None or face_value < 50:
                raise HTTPException(
                    409,
                    "Mobile Card order is missing a valid face value for inventory.",
                )
            stock_units = Decimal(face_value)
        elif pricing_mode == "usdt":
            if usdt_amount is None or usdt_amount < Decimal(1):
                raise HTTPException(
                    409,
                    "USDT order is missing a valid amount for inventory.",
                )
            stock_units = usdt_amount
        else:
            stock_units = Decimal(item_quantity)

        quantities[product_id] = (
            quantities.get(product_id, Decimal(0)) + stock_units
        )

    return quantities


async def _lock_products(db: AsyncSession, quantities: dict) -> dict:
    """Lock affected products in a stable order to prevent overselling and deadlocks."""
    if not quantities:
        return {}

    product_ids = sorted(quantities, key=str)
    result = await db.scalars(
        select(Product)
        .where(Product.id.in_(product_ids))
        .order_by(Product.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    products = {product.id: product for product in result}

    if set(product_ids) - set(products):
        raise HTTPException(409, "One or more products in this order are no longer available")

    return products


async def reserve_order_inventory(db: AsyncSession, order: Order) -> None:
    """Reserve stock for a newly created order. Safe to call more than once."""
    if order.inventory_status == InventoryStatus.RESERVED:
        return
    if order.inventory_status != InventoryStatus.NOT_APPLICABLE:
        raise HTTPException(409, "This order is not eligible for an inventory reservation")

    quantities = await _order_quantities(db, order)
    products = await _lock_products(db, quantities)

    for product_id, quantity in quantities.items():
        product = products[product_id]
        if product.available_quantity < quantity:
            raise HTTPException(
                409,
                f"Insufficient stock for {product.name}. "
                f"Available: {product.available_quantity}; requested: {quantity}.",
            )

    for product_id, quantity in quantities.items():
        products[product_id].reserved_quantity += quantity

    order.inventory_status = InventoryStatus.RESERVED


async def commit_order_inventory(db: AsyncSession, order: Order) -> None:
    """Convert a live reservation into a permanent stock deduction exactly once."""
    if order.inventory_status in (InventoryStatus.NOT_APPLICABLE, InventoryStatus.COMMITTED):
        return
    if order.inventory_status != InventoryStatus.RESERVED:
        raise HTTPException(409, "This order has no active stock reservation")

    quantities = await _order_quantities(db, order)
    products = await _lock_products(db, quantities)

    for product_id, quantity in quantities.items():
        product = products[product_id]
        if product.reserved_quantity < quantity or product.stock_quantity < quantity:
            raise HTTPException(409, f"Inventory reservation is inconsistent for {product.name}")

    for product_id, quantity in quantities.items():
        product = products[product_id]
        product.reserved_quantity -= quantity
        product.stock_quantity -= quantity

    order.inventory_status = InventoryStatus.COMMITTED


async def commit_late_order_inventory(db: AsyncSession, order: Order) -> None:
    """Settle an expired order only if its stock can be acquired again now."""
    if order.inventory_status == InventoryStatus.RELEASED:
        quantities = await _order_quantities(db, order)
        products = await _lock_products(db, quantities)

        for product_id, quantity in quantities.items():
            product = products[product_id]
            if product.available_quantity < quantity:
                raise HTTPException(
                    409,
                    f"Cannot approve this late payment: insufficient remaining stock for {product.name}.",
                )

        # Product rows are locked; deduct directly in this transaction.
        for product_id, quantity in quantities.items():
            products[product_id].stock_quantity -= quantity

        order.inventory_status = InventoryStatus.COMMITTED
        return

    # If expiry has not released the reservation, settle that reservation.
    await commit_order_inventory(db, order)


async def release_order_inventory(db: AsyncSession, order: Order) -> None:
    """Release an unpaid order's reservation exactly once."""
    if order.inventory_status in (InventoryStatus.NOT_APPLICABLE, InventoryStatus.RELEASED):
        return
    if order.inventory_status == InventoryStatus.COMMITTED:
        return

    quantities = await _order_quantities(db, order)
    products = await _lock_products(db, quantities)

    previous_available = {
        product_id: product.available_quantity
        for product_id, product in products.items()
    }

    for product_id, quantity in quantities.items():
        product = products[product_id]
        if product.reserved_quantity < quantity:
            raise HTTPException(409, f"Inventory reservation is inconsistent for {product.name}")

    for product_id, quantity in quantities.items():
        products[product_id].reserved_quantity -= quantity

    for product_id, product in products.items():
        if (
            previous_available[product_id] == 0
            and product.available_quantity > 0
            and product.is_active
        ):
            await record_product_notification_event(db, product, BACK_IN_STOCK)

    order.inventory_status = InventoryStatus.RELEASED
