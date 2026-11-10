import re
import uuid
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import (
    AdminUser, BankTransaction, BankTransactionStatus, Device, Order, OrderStatus,
    Payment, PaymentStatus, ReceivingAccount, VerificationMethod,
)
from app.schemas.order import PaymentClaimIn
from app.schemas.payment import BankTransactionIn
from app.services.orders import expire_if_due, lock_row, now_utc

ACTIVE_CLAIM_STATUSES = (PaymentStatus.PENDING, PaymentStatus.NEEDS_REVIEW, PaymentStatus.VERIFIED)
CLAIMABLE_ORDER_STATUSES = (OrderStatus.PENDING_PAYMENT, OrderStatus.PAYMENT_SUBMITTED, OrderStatus.EXPIRED)
AUTO_VERIFIABLE_ORDER_STATUSES = (OrderStatus.PENDING_PAYMENT, OrderStatus.PAYMENT_SUBMITTED)
ADMIN_APPROVABLE_ORDER_STATUSES = (OrderStatus.PENDING_PAYMENT, OrderStatus.PAYMENT_SUBMITTED, OrderStatus.EXPIRED)


def normalize_reference(reference: str) -> str:
    return re.sub(r"\s+", "", reference).upper()


# ------------------------------------------------------------------ customer claim
async def submit_claim(db: AsyncSession, order: Order, payload: PaymentClaimIn) -> Payment:
    order = await lock_row(db, Order, order.id)  # serialize concurrent claims on one order
    expire_if_due(order)

    if order.status not in CLAIMABLE_ORDER_STATUSES:
        raise HTTPException(409, f"This order is {order.status.value} and cannot accept a payment")

    already = await db.scalar(
        select(Payment.id).where(Payment.order_id == order.id, Payment.status.in_(ACTIVE_CLAIM_STATUSES))
    )
    if already:
        raise HTTPException(409, "A payment for this order is already being processed")

    # If the customer names the account they paid, it must be an active account for that method.
    if payload.receiving_account_id is not None:
        account = await db.get(ReceivingAccount, payload.receiving_account_id)
        if account is None or not account.is_active or account.method != payload.method:
            raise HTTPException(422, "That receiving account is not available for the chosen payment method")

    payment = Payment(
        order_id=order.id,
        method=payload.method,
        amount=order.total_amount,      # expected amount comes from the server, never the customer
        currency=order.currency,
        receiving_account_id=payload.receiving_account_id,
        claimed_reference=normalize_reference(payload.reference),
        payer_name=payload.payer_name,
        payer_phone=payload.payer_phone,
        proof_url=payload.proof_url,
    )
    db.add(payment)
    if order.status == OrderStatus.PENDING_PAYMENT:
        order.status = OrderStatus.PAYMENT_SUBMITTED
    await db.commit()

    await match_payment(db, payment.id)  # the notification may already be waiting
    await db.commit()
    await db.refresh(payment)
    return payment


# ------------------------------------------------------------------ matching
def _problems(payment: Payment, tx: BankTransaction, order: Order) -> list[str]:
    problems: list[str] = []
    if tx.status == BankTransactionStatus.IGNORED:
        problems.append("The matching bank transaction was dismissed by an admin")
    elif tx.payment_id is not None and tx.payment_id != payment.id:
        problems.append("This transaction reference is already linked to a different payment")
    if tx.amount != payment.amount or tx.currency != payment.currency:
        problems.append(
            f"Amount mismatch: expected {payment.amount} {payment.currency}, "
            f"received {tx.amount} {tx.currency}"
        )
    if tx.received_at < order.created_at - timedelta(minutes=settings.RECEIVED_AT_TOLERANCE_MINUTES):
        problems.append("The transaction was received before the order was created")
    if order.status not in AUTO_VERIFIABLE_ORDER_STATUSES:
        problems.append(f"The order is {order.status.value}")
    # Scope matching to the receiving account (only checked when both sides know their account).
    if (
        payment.receiving_account_id is not None
        and tx.receiving_account_id is not None
        and payment.receiving_account_id != tx.receiving_account_id
    ):
        problems.append("The payment arrived on a different receiving account than the customer claimed")
    return problems


async def match_payment(db: AsyncSession, payment_id: uuid.UUID) -> None:
    """Compare one customer claim with independently received evidence. Caller commits."""
    payment = await lock_row(db, Payment, payment_id)
    if payment is None or payment.status != PaymentStatus.PENDING:
        return

    tx = await db.scalar(
        select(BankTransaction)
        .where(
            BankTransaction.method == payment.method,
            BankTransaction.reference == payment.claimed_reference,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if tx is None:
        return  # no evidence yet; stays PENDING until the device reports it

    order = await lock_row(db, Order, payment.order_id)
    problems = _problems(payment, tx, order)

    if problems:
        payment.status = PaymentStatus.NEEDS_REVIEW
        payment.review_reason = "; ".join(problems)
        if tx.payment_id is None and tx.status == BankTransactionStatus.UNMATCHED:
            tx.payment_id = payment.id  # attach as candidate evidence for the admin
            tx.status = BankTransactionStatus.REVIEW
        return

    now = now_utc()
    payment.status = PaymentStatus.VERIFIED
    payment.verification_method = VerificationMethod.AUTO
    payment.verified_at = now
    tx.status = BankTransactionStatus.MATCHED
    tx.payment_id = payment.id
    tx.matched_at = now
    order.status = OrderStatus.PAID


# ------------------------------------------------------------------ device ingestion
async def ingest_transaction(
    db: AsyncSession, device: Device, payload: BankTransactionIn
) -> tuple[BankTransaction, bool]:
    reference = normalize_reference(payload.reference)
    tx = BankTransaction(
        device_id=device.id,
        receiving_account_id=device.receiving_account_id,
        method=payload.method,
        reference=reference,
        amount=payload.amount,
        currency=payload.currency.upper(),
        sender_name=payload.sender_name,
        sender_phone=payload.sender_phone,
        received_at=payload.received_at,
        raw_message=payload.raw_message,
    )
    db.add(tx)
    try:
        await db.commit()  # store the evidence FIRST, independent of any matching outcome
    except IntegrityError:
        await db.rollback()
        existing = await db.scalar(
            select(BankTransaction).where(
                BankTransaction.method == payload.method, BankTransaction.reference == reference
            )
        )
        if existing is None:
            raise
        if existing.amount != payload.amount or existing.currency != payload.currency.upper():
            raise HTTPException(409, "A transaction with this reference exists with a different amount or currency")
        return existing, True  # device retry / duplicate SMS: idempotent

    waiting = (await db.scalars(
        select(Payment.id)
        .where(
            Payment.method == tx.method,
            Payment.claimed_reference == reference,
            Payment.status == PaymentStatus.PENDING,
        )
        .order_by(Payment.created_at)
    )).all()
    for payment_id in waiting:
        await match_payment(db, payment_id)
        await db.commit()

    await db.refresh(tx)
    return tx, False


# ------------------------------------------------------------------ admin decisions
async def approve_payment(
    db: AsyncSession,
    payment_id: uuid.UUID,
    admin: AdminUser,
    bank_transaction_id: uuid.UUID | None,
    note: str | None,
    can_override: bool,
) -> Payment:
    payment = await lock_row(db, Payment, payment_id)
    if payment is None:
        raise HTTPException(404, "Payment not found")
    if payment.status not in (PaymentStatus.PENDING, PaymentStatus.NEEDS_REVIEW):
        raise HTTPException(409, f"Payment is already {payment.status.value}")

    candidate = await db.scalar(
        select(BankTransaction)
        .where(BankTransaction.payment_id == payment.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    tx = candidate
    if bank_transaction_id is not None and (candidate is None or candidate.id != bank_transaction_id):
        tx = await lock_row(db, BankTransaction, bank_transaction_id)
        if tx is None:
            raise HTTPException(404, "Bank transaction not found")
        if tx.status not in (BankTransactionStatus.UNMATCHED, BankTransactionStatus.REVIEW) or tx.payment_id not in (None, payment.id):
            raise HTTPException(409, "That bank transaction is not available for matching")
        if candidate is not None:  # release the previous candidate
            candidate.payment_id = None
            candidate.status = BankTransactionStatus.UNMATCHED
            await db.flush()

    order = await lock_row(db, Order, payment.order_id)
    if order.status not in ADMIN_APPROVABLE_ORDER_STATUSES:
        raise HTTPException(409, f"The order is {order.status.value}; resolve that first")

    now = now_utc()
    if tx is None:
        if not can_override:
            raise HTTPException(403, "Approving without bank evidence requires the payments:override permission")
        if not note or len(note.strip()) < 5:
            raise HTTPException(400, "A note (min 5 characters) is required when approving without bank evidence")
        payment.verification_method = VerificationMethod.OVERRIDE
    else:
        if (tx.amount != payment.amount or tx.currency != payment.currency) and not (note and note.strip()):
            raise HTTPException(400, "A note is required when approving an amount mismatch")
        payment.verification_method = VerificationMethod.MANUAL
        tx.status = BankTransactionStatus.MATCHED
        tx.payment_id = payment.id
        tx.matched_at = now

    payment.status = PaymentStatus.VERIFIED
    payment.admin_note = note
    payment.reviewed_by = admin.id
    payment.reviewed_at = now
    payment.verified_at = now
    order.status = OrderStatus.PAID
    await db.commit()
    return payment


async def reject_payment(db: AsyncSession, payment_id: uuid.UUID, admin: AdminUser, reason: str) -> Payment:
    payment = await lock_row(db, Payment, payment_id)
    if payment is None:
        raise HTTPException(404, "Payment not found")
    if payment.status not in (PaymentStatus.PENDING, PaymentStatus.NEEDS_REVIEW):
        raise HTTPException(409, f"Payment is already {payment.status.value}")

    candidate = await db.scalar(
        select(BankTransaction)
        .where(BankTransaction.payment_id == payment.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    order = await lock_row(db, Order, payment.order_id)

    if candidate is not None:  # free the evidence so it can match something else
        candidate.payment_id = None
        candidate.status = BankTransactionStatus.UNMATCHED
    payment.status = PaymentStatus.REJECTED
    payment.admin_note = reason
    payment.reviewed_by = admin.id
    payment.reviewed_at = now_utc()

    if order.status == OrderStatus.PAYMENT_SUBMITTED:  # customer may try again
        order.status = OrderStatus.PENDING_PAYMENT
        expire_if_due(order)
    await db.commit()
    return payment
