import uuid
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import (
    BankTransaction,
    BankTransactionStatus,
    PaymentMethod,
    VerificationMethod,
    WalletDeposit,
    WalletDepositStatus,
    WalletTransactionType,
)
from app.services.orders import lock_row, now_utc
from app.services.public_activity import enqueue_public_activity
from app.services.wallet import get_or_create_wallet_account, post_wallet_transaction
from app.services.wallet_notifications import (
    enqueue_wallet_deposit_notifications,
    enqueue_wallet_deposit_rejected_notification,
)


async def approve_wallet_deposit(
    db: AsyncSession,
    deposit_id: uuid.UUID,
    admin,
    bank_transaction_id: uuid.UUID | None,
    note: str | None,
    can_override: bool,
) -> WalletDeposit:
    deposit = await lock_row(db, WalletDeposit, deposit_id)
    if deposit is None:
        raise HTTPException(404, "Wallet deposit not found")
    if deposit.status not in (WalletDepositStatus.PENDING, WalletDepositStatus.NEEDS_REVIEW):
        raise HTTPException(409, f"Wallet deposit is already {deposit.status.value}")

    candidate = await db.scalar(
        select(BankTransaction)
        .where(BankTransaction.wallet_deposit_id == deposit.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    tx = candidate
    if bank_transaction_id is not None and (candidate is None or candidate.id != bank_transaction_id):
        tx = await lock_row(db, BankTransaction, bank_transaction_id)
        if tx is None:
            raise HTTPException(404, "Bank transaction not found")
        if (
            tx.status not in (BankTransactionStatus.UNMATCHED, BankTransactionStatus.REVIEW)
            or tx.payment_id is not None
            or tx.wallet_deposit_id not in (None, deposit.id)
        ):
            raise HTTPException(409, "That bank transaction is not available for this wallet deposit")

    override_reasons: list[str] = []
    if tx is None:
        override_reasons.append("No independent bank transaction was supplied")
    else:
        if tx.payment_id is not None:
            raise HTTPException(409, "This bank transaction already funds an order payment")
        if tx.wallet_deposit_id not in (None, deposit.id):
            raise HTTPException(409, "This bank transaction is linked to another wallet deposit")
        if tx.status not in (BankTransactionStatus.UNMATCHED, BankTransactionStatus.REVIEW):
            raise HTTPException(409, "This bank transaction is not available for review")

        if tx.method != deposit.method:
            override_reasons.append("Payment method does not match")
        if tx.amount != deposit.amount or tx.currency != deposit.currency:
            override_reasons.append("Transaction amount or currency does not match")
        tolerance = timedelta(minutes=settings.RECEIVED_AT_TOLERANCE_MINUTES)
        if tx.received_at < deposit.created_at - tolerance:
            override_reasons.append("Transaction predates the wallet deposit claim")
        if (
            deposit.receiving_account_id is not None
            and tx.receiving_account_id is not None
            and deposit.receiving_account_id != tx.receiving_account_id
        ):
            override_reasons.append("Transaction was received on a different account")
        if tx.method == PaymentMethod.BANK_TRANSFER:
            if tx.cbe_verified is not True:
                override_reasons.append("CBE receipt verification is incomplete")
            if tx.cbe_recipient_matches is not True:
                override_reasons.append("CBE receiving account is not confirmed as matching")

    if override_reasons:
        if not can_override:
            raise HTTPException(
                403,
                "This deposit requires a Super Admin evidence override: " + "; ".join(override_reasons),
            )
        if not note or len(note.strip()) < 5:
            raise HTTPException(400, "A note (min 5 characters) is required for an evidence override")

    now = now_utc()
    wallet = await get_or_create_wallet_account(db, deposit.customer_id, deposit.currency)
    await post_wallet_transaction(
        db,
        wallet_account_id=wallet.id,
        transaction_type=WalletTransactionType.CREDIT,
        amount=deposit.amount,
        idempotency_key=f"wallet-deposit:{deposit.id}:credit",
        source_type="wallet_deposit",
        source_id=deposit.id,
        note=f"Wallet deposit {deposit.id} manually verified",
        created_by=admin.id,
    )

    if tx is not None:
        if candidate is not None and candidate.id != tx.id:
            candidate.wallet_deposit_id = None
            candidate.status = BankTransactionStatus.UNMATCHED
        tx.wallet_deposit_id = deposit.id
        tx.status = BankTransactionStatus.MATCHED
        tx.matched_at = now
        tx.admin_note = note

    deposit.status = WalletDepositStatus.VERIFIED
    deposit.verification_method = (
        VerificationMethod.OVERRIDE if override_reasons else VerificationMethod.MANUAL
    )
    deposit.verified_at = now
    deposit.reviewed_by = admin.id
    deposit.reviewed_at = now
    deposit.admin_note = note
    deposit.review_reason = None

    await enqueue_public_activity(
        db,
        f"deposit_approved:{deposit.id}",
        "deposit_approved",
        amount=deposit.amount,
        currency=deposit.currency,
    )
    await enqueue_wallet_deposit_notifications(db, deposit)
    await db.commit()
    await db.refresh(deposit)
    return deposit


async def reject_wallet_deposit(
    db: AsyncSession,
    deposit_id: uuid.UUID,
    admin,
    reason: str,
) -> WalletDeposit:
    deposit = await lock_row(db, WalletDeposit, deposit_id)
    if deposit is None:
        raise HTTPException(404, "Wallet deposit not found")
    if deposit.status not in (WalletDepositStatus.PENDING, WalletDepositStatus.NEEDS_REVIEW):
        raise HTTPException(409, f"Wallet deposit is already {deposit.status.value}")

    candidate = await db.scalar(
        select(BankTransaction)
        .where(BankTransaction.wallet_deposit_id == deposit.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if candidate is not None:
        if candidate.payment_id is not None:
            raise HTTPException(409, "A transaction linked to an order payment cannot be released")
        candidate.wallet_deposit_id = None
        candidate.status = BankTransactionStatus.UNMATCHED
        candidate.matched_at = None
        candidate.admin_note = f"Released after wallet deposit rejection: {reason.strip()}"

    now = now_utc()
    deposit.status = WalletDepositStatus.REJECTED
    deposit.admin_note = reason.strip()
    deposit.reviewed_by = admin.id
    deposit.reviewed_at = now
    deposit.review_reason = reason.strip()
    await enqueue_public_activity(
        db,
        f"deposit_rejected:{deposit.id}",
        "deposit_rejected",
        amount=deposit.amount,
        currency=deposit.currency,
    )
    await enqueue_wallet_deposit_rejected_notification(db, deposit)
    await db.commit()
    await db.refresh(deposit)
    return deposit
