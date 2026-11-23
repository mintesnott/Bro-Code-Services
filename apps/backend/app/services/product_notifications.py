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

    snapshot = {
        "product_id": str(product.id),
        "name": product.name,
        "description": product.description,
        "price": str(Decimal(product.price)),
        "currency": product.currency,
        "available_quantity": product.available_quantity,
        "details": product.details,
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
