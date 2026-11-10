from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import DbSession, require_permission
from app.core.permissions import Permission
from app.models import Customer, Order, OrderStatus, Payment, PaymentStatus
from app.schemas.order import CustomerOut, OrderOut
from app.schemas.payment import OrderAdminDetail, PaymentAdminOut
from app.services.orders import (
    ALLOWED_TRANSITIONS, expire_if_due, expire_stale_orders, load_order, lock_row,
)

router = APIRouter(prefix="/admin/orders", tags=["admin: orders"])


class OrderStatusUpdate(BaseModel):
    status: OrderStatus


@router.get("", response_model=list[OrderOut], dependencies=[Depends(require_permission(Permission.ORDERS_VIEW))])
async def list_orders(db: DbSession, status: OrderStatus | None = None, limit: int = 50, offset: int = 0):
    await expire_stale_orders(db)  # make sure stale pending orders show as expired
    stmt = select(Order).options(selectinload(Order.items)).order_by(Order.created_at.desc())
    if status:
        stmt = stmt.where(Order.status == status)
    return (await db.scalars(stmt.limit(min(limit, 200)).offset(offset))).all()


@router.get("/{order_number}", response_model=OrderAdminDetail, dependencies=[Depends(require_permission(Permission.ORDERS_VIEW))])
async def order_detail(order_number: str, db: DbSession):
    order = await db.scalar(
        select(Order).options(selectinload(Order.items)).where(Order.order_number == order_number.upper())
    )
    if not order:
        raise HTTPException(404, "Order not found")
    customer = await db.get(Customer, order.customer_id)
    payments = (await db.scalars(
        select(Payment).where(Payment.order_id == order.id).order_by(Payment.created_at)
    )).all()
    return OrderAdminDetail(
        **OrderOut.model_validate(order).model_dump(),
        customer=CustomerOut.model_validate(customer),
        payments=[PaymentAdminOut.model_validate(p) for p in payments],
    )


@router.post("/{order_number}/status", response_model=OrderOut, dependencies=[Depends(require_permission(Permission.ORDERS_MANAGE))])
async def change_status(order_number: str, payload: OrderStatusUpdate, db: DbSession):
    order_id = await db.scalar(select(Order.id).where(Order.order_number == order_number.upper()))
    if not order_id:
        raise HTTPException(404, "Order not found")
    order = await lock_row(db, Order, order_id)
    expire_if_due(order)

    if payload.status not in ALLOWED_TRANSITIONS[order.status]:
        raise HTTPException(409, f"Cannot move an order from {order.status.value} to {payload.status.value}")
    if payload.status == OrderStatus.CANCELLED:
        open_claim = await db.scalar(select(Payment.id).where(
            Payment.order_id == order.id,
            Payment.status.in_((PaymentStatus.PENDING, PaymentStatus.NEEDS_REVIEW)),
        ))
        if open_claim:
            raise HTTPException(409, "Resolve the pending payment (approve or reject) before cancelling")

    order.status = payload.status
    await db.commit()
    return await load_order(db, order.id)
