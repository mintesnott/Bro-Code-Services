import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import Permission, has_permission
from app.models import (
    BankTransaction, BankTransactionStatus, DeviceMessage, MessageStatus, Payment, PaymentStatus,
)
from app.schemas.payment import (
    ApproveIn, BankTransactionOut, DeviceMessageOut, PaymentAdminOut, ReasonIn,
)
from app.services.orders import lock_row
from app.services.payments import approve_payment, match_payment, reject_payment

router = APIRouter(
    prefix="/admin",
    tags=["admin: payment verification"],
    dependencies=[Depends(require_permission(Permission.PAYMENTS_REVIEW))],
)


@router.get("/payments", response_model=list[PaymentAdminOut])
async def list_payments(db: DbSession, status: PaymentStatus | None = None, limit: int = 50, offset: int = 0):
    stmt = select(Payment).order_by(Payment.created_at.desc())
    if status:
        stmt = stmt.where(Payment.status == status)
    return (await db.scalars(stmt.limit(min(limit, 200)).offset(offset))).all()


@router.get("/bank-transactions", response_model=list[BankTransactionOut])
async def list_bank_transactions(
    db: DbSession, status: BankTransactionStatus | None = None, limit: int = 50, offset: int = 0
):
    stmt = select(BankTransaction).order_by(BankTransaction.received_at.desc())
    if status:
        stmt = stmt.where(BankTransaction.status == status)
    return (await db.scalars(stmt.limit(min(limit, 200)).offset(offset))).all()


@router.get("/device-messages", response_model=list[DeviceMessageOut])
async def list_device_messages(
    db: DbSession, status: MessageStatus | None = None, limit: int = 50, offset: int = 0
):
    """Everything the phone forwarded. Use status=failed / unrecognized to spot new SMS formats."""
    stmt = select(DeviceMessage).order_by(DeviceMessage.received_at.desc())
    if status:
        stmt = stmt.where(DeviceMessage.status == status)
    return (await db.scalars(stmt.limit(min(limit, 200)).offset(offset))).all()


@router.post("/payments/{payment_id}/rematch", response_model=PaymentAdminOut)
async def rematch(payment_id: uuid.UUID, db: DbSession):
    """Re-run matching for a payment that is still pending (e.g. after a rule change or a fix)."""
    if await db.get(Payment, payment_id) is None:
        raise HTTPException(404, "Payment not found")
    await match_payment(db, payment_id)
    await db.commit()
    payment = await db.get(Payment, payment_id)
    await db.refresh(payment)
    return payment


@router.post("/payments/{payment_id}/approve", response_model=PaymentAdminOut)
async def approve(payment_id: uuid.UUID, payload: ApproveIn, admin: CurrentAdmin, db: DbSession):
    return await approve_payment(
        db, payment_id, admin, payload.bank_transaction_id, payload.note,
        can_override=has_permission(admin.role, Permission.PAYMENTS_OVERRIDE),
    )


@router.post("/payments/{payment_id}/reject", response_model=PaymentAdminOut)
async def reject(payment_id: uuid.UUID, payload: ReasonIn, admin: CurrentAdmin, db: DbSession):
    return await reject_payment(db, payment_id, admin, payload.reason)


@router.post("/bank-transactions/{tx_id}/ignore", response_model=BankTransactionOut)
async def ignore_transaction(tx_id: uuid.UUID, payload: ReasonIn, db: DbSession):
    tx = await lock_row(db, BankTransaction, tx_id)
    if tx is None:
        raise HTTPException(404, "Bank transaction not found")
    if tx.status != BankTransactionStatus.UNMATCHED:
        raise HTTPException(409, f"Only unmatched transactions can be dismissed (this one is {tx.status.value})")
    tx.status = BankTransactionStatus.IGNORED
    tx.admin_note = payload.reason
    await db.commit()
    await db.refresh(tx)
    return tx
