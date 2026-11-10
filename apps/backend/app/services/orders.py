import secrets
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.models import Customer, Order, OrderItem, OrderStatus, Product
from app.schemas.order import OrderCreate
from app.services.catalog import category_chain_active

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I confusion

# PAID is deliberately absent as a target: an order only becomes PAID through payment verification.
ALLOWED_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.PENDING_PAYMENT: {OrderStatus.CANCELLED, OrderStatus.EXPIRED},
    OrderStatus.PAYMENT_SUBMITTED: {OrderStatus.CANCELLED},
    OrderStatus.PAID: {OrderStatus.PROCESSING, OrderStatus.COMPLETED, OrderStatus.REFUNDED},
    OrderStatus.PROCESSING: {OrderStatus.COMPLETED, OrderStatus.REFUNDED},
    OrderStatus.COMPLETED: {OrderStatus.REFUNDED},
    OrderStatus.CANCELLED: set(),
    OrderStatus.EXPIRED: {OrderStatus.CANCELLED},
    OrderStatus.REFUNDED: set(),
}


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


async def lock_row(db: AsyncSession, model, row_id: uuid.UUID):
    """SELECT ... FOR UPDATE with fresh data. Lock order everywhere: payment -> bank tx -> order."""
    return await db.scalar(
        select(model)
        .where(model.id == row_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def expire_if_due(order: Order) -> None:
    """Lazy expiry: evaluated whenever a single order is touched."""
    if order.status == OrderStatus.PENDING_PAYMENT and order.expires_at <= now_utc():
        order.status = OrderStatus.EXPIRED


async def expire_stale_orders(db: AsyncSession) -> int:
    """Bulk expiry, so lists never show long-expired orders as still awaiting payment."""
    result = await db.execute(
        update(Order)
        .where(Order.status == OrderStatus.PENDING_PAYMENT, Order.expires_at <= now_utc())
        .values(status=OrderStatus.EXPIRED)
    )
    await db.commit()
    return result.rowcount


async def load_order(db: AsyncSession, order_id: uuid.UUID) -> Order:
    return await db.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.id == order_id)
        .execution_options(populate_existing=True)
    )


async def get_customer_order(db: AsyncSession, order_number: str, telegram_id: int) -> Order:
    order = await db.scalar(
        select(Order)
        .join(Customer, Customer.id == Order.customer_id)
        .options(selectinload(Order.items))
        .where(Order.order_number == order_number.strip().upper(), Customer.telegram_id == telegram_id)
    )
    if order is None:
        raise HTTPException(404, "Order not found")
    return order


async def create_order(db: AsyncSession, customer: Customer, payload: OrderCreate) -> Order:
    ids = {line.product_id for line in payload.items}
    products = {
        p.id: p for p in (await db.scalars(select(Product).where(Product.id.in_(ids)))).all()
    }

    items: list[OrderItem] = []
    total = Decimal("0")
    currency: str | None = None

    for line in payload.items:
        product = products.get(line.product_id)
        if (
            product is None
            or not product.is_active
            or not await category_chain_active(db, product.category_id)
        ):
            raise HTTPException(422, f"Product {line.product_id} is not available")

        currency = currency or product.currency
        if product.currency != currency:
            raise HTTPException(422, "All items in one order must use the same currency")

        # Keep only the fields the admin declared, and enforce the required ones.
        customer_input: dict[str, str] = {}
        for field in product.input_fields or []:
            value = (line.customer_input.get(field["key"]) or "").strip()
            if field.get("required", True) and not value:
                raise HTTPException(422, f"'{field.get('label', field['key'])}' is required for {product.name}")
            if value:
                customer_input[field["key"]] = value

        items.append(OrderItem(
            product_id=product.id,
            product_name=product.name,   # snapshots: later catalog edits can't change this order
            unit_price=product.price,
            quantity=line.quantity,
            customer_input=customer_input or None,
        ))
        total += product.price * line.quantity

    for _ in range(5):
        number = "BC-" + "".join(secrets.choice(_ALPHABET) for _ in range(8))
        if not await db.scalar(select(Order.id).where(Order.order_number == number)):
            break
    else:
        raise HTTPException(500, "Could not generate an order number, please retry")

    order = Order(
        order_number=number,
        customer_id=customer.id,
        total_amount=total,
        currency=currency,
        notes=payload.notes,
        expires_at=now_utc() + timedelta(minutes=settings.ORDER_EXPIRY_MINUTES),
        items=items,
    )
    db.add(order)
    await db.commit()
    return await load_order(db, order.id)
