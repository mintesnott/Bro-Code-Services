from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Customer,
    Product,
    ProductNotificationEvent,
    ProductNotificationOutbox,
)

NEW_PRODUCT = "new_product"
BACK_IN_STOCK = "back_in_stock"


async def record_product_notification_event(
    db: AsyncSession,
    product: Product,
    event_type: str,
) -> ProductNotificationEvent:
    """Record an event and queue it for all eligible Telegram customers.

    Blocked customers and customers without Telegram IDs are excluded.
    The caller owns the transaction. This function never commits.
    """
    if event_type not in (NEW_PRODUCT, BACK_IN_STOCK):
        raise ValueError(f"Unsupported product notification event: {event_type}")

    if not product.is_active or product.available_quantity <= 0:
        raise ValueError(
            "Product notification events require an active, available product"
        )

    is_usdt = product.pricing_mode == "usdt"
    available_quantity = (
        format(Decimal(product.available_quantity), "f")
        if is_usdt
        else int(product.available_quantity)
    )
    snapshot = {
        "product_id": str(product.id),
        "name": product.name,
        "description": product.description,
        "price": (
            None
            if is_usdt or product.price is None
            else str(Decimal(product.price))
        ),
        "currency": product.currency,
        "available_quantity": available_quantity,
        "details": product.details,
        "pricing_mode": product.pricing_mode,
        "usdt_rate": (
            str(Decimal(product.usdt_rate))
            if is_usdt and product.usdt_rate is not None
            else None
        ),
    }

    event = ProductNotificationEvent(
        product_id=product.id,
        event_type=event_type,
        product_snapshot=snapshot,
    )
    db.add(event)
    await db.flush()

    customer_ids = await db.scalars(
        select(Customer.id).where(
            Customer.is_blocked.is_(False),
            Customer.telegram_id.is_not(None),
        )
    )

    db.add_all(
        ProductNotificationOutbox(
            event_id=event.id,
            customer_id=customer_id,
        )
        for customer_id in customer_ids
    )

    return event
