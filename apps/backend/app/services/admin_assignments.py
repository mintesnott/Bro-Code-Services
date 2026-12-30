from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import AdminNotificationOutbox, AdminRotation, Order, OrderAssignment
from app.services.public_activity import enqueue_public_activity


def configured_admin_ids() -> list[int]:
    raw = (settings.ADMIN_IDS or "").strip()
    if not raw:
        raise HTTPException(503, "Admin assignment is not configured: ADMIN_IDS is empty")

    parts = [part.strip() for part in raw.split(",")]
    if any(not part or not part.isdecimal() for part in parts):
        raise HTTPException(
            503,
            "Admin assignment is not configured: ADMIN_IDS must contain comma-separated positive integers",
        )

    ids = [int(part) for part in parts]
    if any(admin_id <= 0 for admin_id in ids):
        raise HTTPException(503, "Telegram admin IDs must be positive")
    if len(ids) != len(set(ids)):
        raise HTTPException(503, "ADMIN_IDS contains duplicate IDs")

    return ids


async def assign_paid_order(db: AsyncSession, order: Order) -> OrderAssignment:
    existing = await db.scalar(
        select(OrderAssignment).where(OrderAssignment.order_id == order.id)
    )
    if existing is not None:
        return existing

    admin_ids = configured_admin_ids()

    rotation = await db.scalar(
        select(AdminRotation)
        .where(AdminRotation.id == 1)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if rotation is None:
        raise HTTPException(
            503,
            "Admin rotation is not initialized; database migration may be incomplete",
        )

    try:
        previous_index = admin_ids.index(rotation.last_admin_telegram_id)
    except ValueError:
        next_admin_id = admin_ids[0]
    else:
        next_admin_id = admin_ids[(previous_index + 1) % len(admin_ids)]

    rotation.last_admin_telegram_id = next_admin_id

    assignment = OrderAssignment(
        order_id=order.id,
        assigned_admin_telegram_id=next_admin_id,
    )
    db.add(assignment)
    await db.flush()

    await enqueue_public_activity(
        db,
        event_key=f"delivery_assigned:{assignment.id}",
        event_type="delivery_assigned",
        order_number=order.order_number,
    )

    db.add(
        AdminNotificationOutbox(
            assignment_id=assignment.id,
            assigned_admin_telegram_id=next_admin_id,
        )
    )
    return assignment
