from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import Permission
from app.models import (
    AdminUser, Customer, Order, OrderAssignment, OrderStatus, Payment, PaymentStatus,
)
from app.schemas.order import CustomerOut, OrderOut
from app.schemas.payment import (
    AdminIdentityOut, LatestPaymentOut, OrderAdminDetail,
    OrderAdminListOut, PaymentAdminOut,
)
from app.services.orders import (
    ALLOWED_TRANSITIONS, expire_if_due, expire_stale_orders, load_order, lock_row,
)

router = APIRouter(prefix="/admin/orders", tags=["admin: orders"])


class OrderStatusUpdate(BaseModel):
    status: OrderStatus


async def _ensure_order_access(db: DbSession, admin: CurrentAdmin, order_id):
    if admin.role in ("super_admin", "support"):
        return

    if admin.role != "admin" or admin.telegram_id is None:
        raise HTTPException(404, "Order not found")

    assignment = await db.scalar(
        select(OrderAssignment.id).where(
            OrderAssignment.order_id == order_id,
            OrderAssignment.assigned_admin_telegram_id == admin.telegram_id,
        )
    )
    if assignment is None:
        raise HTTPException(404, "Order not found")


def _latest_payment(payments):
    if not payments:
        return None
    payment = max(payments, key=lambda item: item.created_at)
    return LatestPaymentOut.model_validate(payment)


def _admin_identity(admin_user):
    return AdminIdentityOut.model_validate(admin_user) if admin_user else None


@router.get(
    "",
    response_model=list[OrderAdminListOut],
    dependencies=[Depends(require_permission(Permission.ORDERS_VIEW))],
)
async def list_orders(
    db: DbSession,
    admin: CurrentAdmin,
    status: OrderStatus | None = None,
    limit: int = 50,
    offset: int = 0,
):
    await expire_stale_orders(db)

    stmt = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.payments))
        .order_by(Order.created_at.desc())
    )

    if admin.role == "admin":
        if admin.telegram_id is None:
            stmt = stmt.where(Order.id.is_(None))
        else:
            stmt = stmt.join(
                OrderAssignment, OrderAssignment.order_id == Order.id
            ).where(
                OrderAssignment.assigned_admin_telegram_id == admin.telegram_id
            )
    elif admin.role not in ("super_admin", "support"):
        raise HTTPException(403, "Not authorized")

    if status:
        stmt = stmt.where(Order.status == status)

    result = await db.scalars(
        stmt.limit(min(max(limit, 1), 200)).offset(max(offset, 0))
    )
    orders = list(result.all())

    if not orders:
        return []

    order_ids = [order.id for order in orders]
    assignments = list((await db.scalars(
        select(OrderAssignment).where(OrderAssignment.order_id.in_(order_ids))
    )).all())

    assignment_by_order = {item.order_id: item for item in assignments}
    telegram_ids = {item.assigned_admin_telegram_id for item in assignments}

    admin_users = []
    if telegram_ids:
        admin_users = list((await db.scalars(
            select(AdminUser).where(AdminUser.telegram_id.in_(telegram_ids))
        )).all())

    admin_by_telegram = {item.telegram_id: item for item in admin_users}

    return [
        OrderAdminListOut(
            **OrderOut.model_validate(order).model_dump(),
            latest_payment=_latest_payment(order.payments),
            assigned_admin=_admin_identity(
                admin_by_telegram.get(
                    assignment_by_order[order.id].assigned_admin_telegram_id
                )
            ) if order.id in assignment_by_order else None,
        )
        for order in orders
    ]


@router.get(
    "/{order_number}",
    response_model=OrderAdminDetail,
    dependencies=[Depends(require_permission(Permission.ORDERS_VIEW))],
)
async def order_detail(order_number: str, db: DbSession, admin: CurrentAdmin):
    order = await db.scalar(
        select(Order).options(selectinload(Order.items)).where(
            Order.order_number == order_number.upper()
        )
    )
    if not order:
        raise HTTPException(404, "Order not found")

    await _ensure_order_access(db, admin, order.id)

    customer = await db.get(Customer, order.customer_id)
    payments = list((await db.scalars(
        select(Payment)
        .where(Payment.order_id == order.id)
        .order_by(Payment.created_at)
    )).all())

    assignment = await db.scalar(
        select(OrderAssignment).where(OrderAssignment.order_id == order.id)
    )
    assigned_user = None
    if assignment:
        assigned_user = await db.scalar(
            select(AdminUser).where(
                AdminUser.telegram_id == assignment.assigned_admin_telegram_id
            )
        )

    return OrderAdminDetail(
        **OrderOut.model_validate(order).model_dump(),
        customer=CustomerOut.model_validate(customer),
        payments=[PaymentAdminOut.model_validate(item) for item in payments],
        latest_payment=_latest_payment(payments),
        assigned_admin=_admin_identity(assigned_user),
    )


@router.post(
    "/{order_number}/status",
    response_model=OrderOut,
    dependencies=[Depends(require_permission(Permission.ORDERS_MANAGE))],
)
async def change_status(
    order_number: str,
    payload: OrderStatusUpdate,
    db: DbSession,
    admin: CurrentAdmin,
):
    order_id = await db.scalar(
        select(Order.id).where(Order.order_number == order_number.upper())
    )
    if not order_id:
        raise HTTPException(404, "Order not found")

    order = await lock_row(db, Order, order_id)
    await _ensure_order_access(db, admin, order.id)
    expire_if_due(order)

    if payload.status not in ALLOWED_TRANSITIONS[order.status]:
        raise HTTPException(
            409,
            f"Cannot move an order from {order.status.value} to {payload.status.value}",
        )

    if payload.status == OrderStatus.CANCELLED:
        open_claim = await db.scalar(
            select(Payment.id).where(
                Payment.order_id == order.id,
                Payment.status.in_(
                    (PaymentStatus.PENDING, PaymentStatus.NEEDS_REVIEW)
                ),
            )
        )
        if open_claim:
            raise HTTPException(
                409,
                "Resolve the pending payment (approve or reject) before cancelling",
            )

    order.status = payload.status
    await db.commit()
    return await load_order(db, order.id)
