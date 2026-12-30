from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import OrderItem
from app.models.public_activity import PublicActivityOutbox

ALLOWED_EVENT_TYPES = frozenset(
    {
        "service_completed",
        "deposit_submitted",
        "deposit_approved",
        "deposit_rejected",
        "order_created",
        "order_confirmed",
        "order_cancelled",
        "payment_received",
        "payment_verification_failed",
        "delivery_assigned",
        "delivery_completed",
        "customer_registered",
        "personal_gift_assigned",
        "milestone_reward_awarded",
        "referral_reward_awarded",
        "discount_redeemed",
    }
)

EVENT_FIELDS = {
    "service_completed": frozenset({"service_name", "amount", "currency"}),
    "deposit_submitted": frozenset({"amount", "currency"}),
    "deposit_approved": frozenset({"amount", "currency"}),
    "deposit_rejected": frozenset({"amount", "currency"}),
    "order_created": frozenset(
        {"order_number", "product_names", "amount", "currency"}
    ),
    "order_confirmed": frozenset(
        {"order_number", "product_names", "amount", "currency"}
    ),
    "order_cancelled": frozenset(
        {"order_number", "product_names", "amount", "currency"}
    ),
    "payment_received": frozenset(
        {"order_number", "product_names", "amount", "currency"}
    ),
    "payment_verification_failed": frozenset(
        {"order_number", "product_names", "amount", "currency"}
    ),
    "delivery_assigned": frozenset({"order_number"}),
    "delivery_completed": frozenset({"order_number"}),
    "customer_registered": frozenset(),
    "personal_gift_assigned": frozenset({"campaign_name", "masked_customer_name", "reward_type", "product_name", "amount", "currency"}),
    "milestone_reward_awarded": frozenset({"campaign_name", "reward_type", "product_name", "amount", "currency"}),
    "referral_reward_awarded": frozenset({"campaign_name", "reward_type", "product_name", "amount", "currency"}),
    "discount_redeemed": frozenset({"campaign_name", "amount", "currency"}),
}


def _mask_order_number(value: str) -> str:
    value = value.strip()
    if len(value) <= 5:
        return value
    return f"{value[:3]}***{value[-2:]}"


def _mask_customer_name(value: str | None) -> str:
    normalized = " ".join((value or "").split())
    if not normalized:
        return "Customer"
    return f"{normalized[0]}***"


def _amount_string(value: object) -> str:
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Public activity amount must be numeric") from exc

    if not amount.is_finite():
        raise ValueError("Public activity amount must be finite")

    return format(amount, "f")


async def enqueue_order_public_activity(
    db: AsyncSession,
    order,
    event_type: str,
) -> None:
    """Queue a sanitized announcement using persisted order-item snapshots."""
    if event_type not in {"order_confirmed"}:
        raise ValueError(f"Unsupported order activity event: {event_type}")

    items = list(
        (
            await db.scalars(
                select(OrderItem).where(OrderItem.order_id == order.id)
            )
        ).all()
    )
    await enqueue_public_activity(
        db,
        f"{event_type}:{order.id}",
        event_type,
        order_number=order.order_number,
        product_names=[item.product_name for item in items],
        amount=order.total_amount,
        currency=order.currency,
    )


async def enqueue_public_activity(
    db: AsyncSession,
    event_key: str,
    event_type: str,
    *,
    order_number: str | None = None,
    product_names: list[str] | None = None,
    service_name: str | None = None,
    amount: object | None = None,
    currency: str | None = None,
    occurred_at: datetime | None = None,
    campaign_name: str | None = None,
    customer_name: str | None = None,
    reward_type: str | None = None,
    product_name: str | None = None,
) -> None:
    """Queue a whitelisted public announcement in the caller's transaction."""
    if event_type not in ALLOWED_EVENT_TYPES:
        raise ValueError(f"Unsupported public activity event: {event_type}")

    if not event_key or len(event_key) > 160:
        raise ValueError("Public activity event key must contain 1-160 characters")

    allowed = EVENT_FIELDS[event_type]
    payload: dict[str, object] = {
        "event_type": event_type,
        "occurred_at": (occurred_at or datetime.now(UTC)).isoformat(),
    }

    if order_number is not None and "order_number" in allowed:
        payload["order_number"] = _mask_order_number(order_number)

    if product_names is not None and "product_names" in allowed:
        payload["product_names"] = [
            name.strip()[:160]
            for name in product_names
            if isinstance(name, str) and name.strip()
        ][:10]

    if service_name is not None and "service_name" in allowed:
        payload["service_name"] = service_name.strip()[:160]

    if amount is not None and "amount" in allowed:
        payload["amount"] = _amount_string(amount)

    if currency is not None and "currency" in allowed:
        payload["currency"] = currency.strip().upper()[:12]

    if campaign_name is not None and "campaign_name" in allowed:
        payload["campaign_name"] = campaign_name.strip()[:160]

    if customer_name is not None and "masked_customer_name" in allowed:
        payload["masked_customer_name"] = _mask_customer_name(customer_name)

    if reward_type is not None and "reward_type" in allowed:
        payload["reward_type"] = reward_type.strip()[:40]

    if product_name is not None and "product_name" in allowed:
        payload["product_name"] = product_name.strip()[:160]

    statement = (
        insert(PublicActivityOutbox)
        .values(
            event_key=event_key,
            event_type=event_type,
            payload=payload,
        )
        .on_conflict_do_nothing(
            constraint="uq_public_activity_outbox_event_key"
        )
    )
    await db.execute(statement)
