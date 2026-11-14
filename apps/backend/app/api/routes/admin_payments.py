import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import Permission, has_permission
from app.models import (
    BankTransaction,
    BankTransactionStatus,
    DeviceMessage,
    MessageStatus,
    Order,
    OrderAssignment,
    Payment,
    PaymentStatus,
)
from app.schemas.payment import (
    ApproveIn,
    BankTransactionOut,
    DeviceMessageOut,
    PaymentAdminListOut,
    PaymentAdminOut,
    ReasonIn,
)
from app.services.orders import lock_row
from app.services.payments import approve_payment, match_payment, reject_payment

router = APIRouter(
    prefix="/admin",
    tags=["admin: payment verification"],
    dependencies=[Depends(require_permission(Permission.PAYMENTS_REVIEW))],
)


async def _ensure_payment_access(
    db: DbSession,
    admin: CurrentAdmin,
    payment_id: uuid.UUID,
) -> None:
    if admin.role == "super_admin":
        return

    if admin.role != "admin" or admin.telegram_id is None:
        raise HTTPException(404, "Payment not found")

    assignment = await db.scalar(
        select(OrderAssignment.id)
        .join(Payment, Payment.order_id == OrderAssignment.order_id)
        .where(
            Payment.id == payment_id,
            OrderAssignment.assigned_admin_telegram_id == admin.telegram_id,
        )
    )
    if assignment is None:
        raise HTTPException(404, "Payment not found")


@router.get("/payments", response_model=list[PaymentAdminListOut])
async def list_payments(
    db: DbSession,
    admin: CurrentAdmin,
    status: PaymentStatus | None = None,
    limit: int = 50,
    offset: int = 0,
):
    stmt = (
        select(Payment)
        .options(selectinload(Payment.order).selectinload(Order.customer))
        .order_by(Payment.created_at.desc())
    )

    if admin.role == "admin":
        if admin.telegram_id is None:
            return []

        stmt = (
            stmt.join(OrderAssignment, OrderAssignment.order_id == Payment.order_id)
            .where(OrderAssignment.assigned_admin_telegram_id == admin.telegram_id)
        )

    if status:
        stmt = stmt.where(Payment.status == status)

    payments = (
        await db.scalars(stmt.limit(min(limit, 200)).offset(offset))
    ).all()

    return [
        PaymentAdminListOut(
            **PaymentAdminOut.model_validate(payment).model_dump(),
            order_number=payment.order.order_number,
            customer=payment.order.customer,
        )
        for payment in payments
    ]


@router.get("/bank-transactions", response_model=list[BankTransactionOut])
async def list_bank_transactions(
    db: DbSession,
    admin: CurrentAdmin,
    status: BankTransactionStatus | None = None,
    limit: int = 50,
    offset: int = 0,
):
    stmt = select(BankTransaction).order_by(BankTransaction.received_at.desc())

    if admin.role == "admin":
        if admin.telegram_id is None:
            return []

        stmt = (
            stmt.join(Payment, BankTransaction.payment_id == Payment.id)
            .join(OrderAssignment, OrderAssignment.order_id == Payment.order_id)
            .where(OrderAssignment.assigned_admin_telegram_id == admin.telegram_id)
        )

    if status:
        stmt = stmt.where(BankTransaction.status == status)

    return (await db.scalars(stmt.limit(min(limit, 200)).offset(offset))).all()


@router.get("/device-messages", response_model=list[DeviceMessageOut])
async def list_device_messages(
    db: DbSession,
    admin: CurrentAdmin,
    status: MessageStatus | None = None,
    limit: int = 50,
    offset: int = 0,
):
    """Global device-message diagnostics are restricted to Super Admins."""
    if admin.role != "super_admin":
        raise HTTPException(403, "Only Super Admins can view global device messages")

    stmt = select(DeviceMessage).order_by(DeviceMessage.received_at.desc())
    if status:
        stmt = stmt.where(DeviceMessage.status == status)

    return (await db.scalars(stmt.limit(min(limit, 200)).offset(offset))).all()


@router.post("/payments/{payment_id}/rematch", response_model=PaymentAdminOut)
async def rematch(
    payment_id: uuid.UUID,
    admin: CurrentAdmin,
    db: DbSession,
):
    """Re-run matching only for a payment the current admin may access."""
    await _ensure_payment_access(db, admin, payment_id)
    await match_payment(db, payment_id)
    await db.commit()

    payment = await db.get(Payment, payment_id)
    await db.refresh(payment)
    return payment


@router.post("/payments/{payment_id}/approve", response_model=PaymentAdminOut)
async def approve(
    payment_id: uuid.UUID,
    payload: ApproveIn,
    admin: CurrentAdmin,
    db: DbSession,
):
    await _ensure_payment_access(db, admin, payment_id)

    if admin.role == "admin" and payload.bank_transaction_id is not None:
        linked_transaction = await db.scalar(
            select(BankTransaction.id).where(
                BankTransaction.id == payload.bank_transaction_id,
                BankTransaction.payment_id == payment_id,
            )
        )
        if linked_transaction is None:
            raise HTTPException(
                404,
                "Bank transaction not found for this payment",
            )

    return await approve_payment(
        db,
        payment_id,
        admin,
        payload.bank_transaction_id,
        payload.note,
        can_override=has_permission(admin.role, Permission.PAYMENTS_OVERRIDE),
    )


@router.post("/payments/{payment_id}/reject", response_model=PaymentAdminOut)
async def reject(
    payment_id: uuid.UUID,
    payload: ReasonIn,
    admin: CurrentAdmin,
    db: DbSession,
):
    await _ensure_payment_access(db, admin, payment_id)
    return await reject_payment(db, payment_id, admin, payload.reason)


@router.post("/bank-transactions/{tx_id}/ignore", response_model=BankTransactionOut)
async def ignore_transaction(
    tx_id: uuid.UUID,
    payload: ReasonIn,
    admin: CurrentAdmin,
    db: DbSession,
):
    if admin.role != "super_admin":
        raise HTTPException(403, "Only Super Admins can dismiss global bank transactions")

    tx = await lock_row(db, BankTransaction, tx_id)
    if tx is None:
        raise HTTPException(404, "Bank transaction not found")

    if tx.status != BankTransactionStatus.UNMATCHED:
        raise HTTPException(
            409,
            f"Only unmatched transactions can be dismissed (this one is {tx.status.value})",
        )

    tx.status = BankTransactionStatus.IGNORED
    tx.admin_note = payload.reason
    await db.commit()
    await db.refresh(tx)
    return tx
