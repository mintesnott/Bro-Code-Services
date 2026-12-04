import uuid
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import (
    AdminUser,
    BankTransaction,
    BankTransactionStatus,
    Device,
    Order,
    OrderStatus,
    Payment,
    PaymentStatus,
    ReceivingAccount,
    VerificationMethod,
    WalletDeposit,
    WalletDepositStatus,
)
from app.schemas.order import PaymentClaimIn
from app.schemas.payment import BankTransactionIn
from app.services.admin_assignments import assign_paid_order
from app.services.orders import expire_if_due, lock_row, now_utc
from app.services.rewards import (
    release_order_discount,
    restore_expired_order_discount,
    settle_order_discount,
)
from app.services.sms_parser import account_tail, names_overlap, normalize_reference
from app.services.wallet_deposits import match_wallet_deposit

ACTIVE_CLAIM_STATUSES = (PaymentStatus.PENDING, PaymentStatus.NEEDS_REVIEW, PaymentStatus.VERIFIED)
CLAIMABLE_ORDER_STATUSES = (OrderStatus.PENDING_PAYMENT, OrderStatus.PAYMENT_SUBMITTED, OrderStatus.EXPIRED)
AUTO_VERIFIABLE_ORDER_STATUSES = (OrderStatus.PENDING_PAYMENT, OrderStatus.PAYMENT_SUBMITTED)
ADMIN_APPROVABLE_ORDER_STATUSES = (OrderStatus.PENDING_PAYMENT, OrderStatus.PAYMENT_SUBMITTED, OrderStatus.EXPIRED)


# ------------------------------------------------------------------ customer claim
async def submit_claim(db: AsyncSession, order: Order, payload: PaymentClaimIn) -> Payment:
    order = await lock_row(db, Order, order.id)  # serialize concurrent claims on one order
    await expire_if_due(db, order)

    if order.status not in CLAIMABLE_ORDER_STATUSES:
        raise HTTPException(409, f"This order is {order.status.value} and cannot accept a payment")

    already = await db.scalar(
        select(Payment.id).where(Payment.order_id == order.id, Payment.status.in_(ACTIVE_CLAIM_STATUSES))
    )
    if already:
        raise HTTPException(409, "A payment for this order is already being processed")

    reference = normalize_reference(payload.reference) if payload.reference else None
    if reference is not None and len(reference) > 100:
        raise HTTPException(422, "That transaction reference is too long")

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
        claimed_reference=reference,
        payer_name=payload.payer_name,
        payer_phone=payload.payer_phone,
        payer_account=payload.payer_account,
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
    """Reasons a candidate pair must NOT be auto-verified. Empty list = safe to verify."""
    problems: list[str] = []
    if getattr(tx.method, "value", tx.method) == "bank_transfer":
        if tx.cbe_verified is not True:
            problems.append("CBE receipt verification has not passed")
        if tx.cbe_recipient_matches is False:
            problems.append("CBE receipt confirms a different receiving account")
        elif tx.cbe_recipient_matches is not True:
            problems.append("CBE receiving account has not been confirmed")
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
    # An SMS is not cryptographic proof, so large amounts always get a human look.
    if payment.amount > settings.AUTO_VERIFY_MAX_AMOUNT:
        problems.append(
            f"Amount exceeds the automatic verification limit of {settings.AUTO_VERIFY_MAX_AMOUNT} {payment.currency}"
        )
    return problems


def _identity_matches(payment: Payment, tx: BankTransaction) -> bool:
    """Bank transfers without a reference: same last-4 of the sender account AND a shared name word."""
    claimed_tail = account_tail(payment.payer_account)
    return (
        claimed_tail is not None
        and claimed_tail == account_tail(tx.sender_account_hint)
        and names_overlap(payment.payer_name, tx.sender_name)
    )


async def _apply_and_assign(
    db: AsyncSession,
    payment: Payment,
    tx: BankTransaction,
    order: Order,
    problems: list[str],
) -> None:
    _apply(payment, tx, order, problems)
    if payment.status == PaymentStatus.VERIFIED:
        from app.services.inventory import commit_order_inventory
        await commit_order_inventory(db, order)
    if payment.status == PaymentStatus.VERIFIED and order.status == OrderStatus.PAID:
        await settle_order_discount(db, order)
        await assign_paid_order(db, order)


def _apply(payment: Payment, tx: BankTransaction, order: Order, problems: list[str]) -> None:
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


async def match_payment(db: AsyncSession, payment_id: uuid.UUID) -> None:
    """Compare one customer claim with independently received evidence. Caller commits.

    Lock order everywhere: payment -> bank transaction(s) -> order.
    """
    payment = await lock_row(db, Payment, payment_id)
    if payment is None or payment.status != PaymentStatus.PENDING:
        return

    # ---- reference mode (telebirr, CBE Birr, or a bank transfer where the customer gave an id)
    if payment.claimed_reference:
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
            # The customer may have chosen the wrong payment method. Transaction ids are practically
            # unique across providers, so a transaction with the same id on ANOTHER method is shown
            # to an admin (never auto-verified) instead of leaving the claim silently pending.
            other = await db.scalar(
                select(BankTransaction)
                .where(
                    BankTransaction.reference == payment.claimed_reference,
                    BankTransaction.method != payment.method,
                )
                .order_by(BankTransaction.id)
                .limit(1)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if other is None:
                return  # no evidence yet; stays PENDING until the device reports it
            order = await lock_row(db, Order, payment.order_id)
            problems = [
                (
                    f"Payment method mismatch: the customer chose {payment.method.value} "
                    f"but the transaction arrived as {other.method.value}"
                )
            ] + _problems(payment, other, order)
            await _apply_and_assign(db, payment, other, order, problems)
            return
        order = await lock_row(db, Order, payment.order_id)
        await _apply_and_assign(db, payment, tx, order, _problems(payment, tx, order))
        return

    # ---- identity mode (CBE bank SMS has no id): amount + sender account tail + sender name
    preview = await db.get(Order, payment.order_id)  # created_at never changes, so no lock needed yet
    window_start = preview.created_at - timedelta(minutes=settings.RECEIVED_AT_TOLERANCE_MINUTES)
    candidates = (await db.scalars(
        select(BankTransaction)
        .where(
            BankTransaction.method == payment.method,
            BankTransaction.status == BankTransactionStatus.UNMATCHED,
            BankTransaction.payment_id.is_(None),
            BankTransaction.amount == payment.amount,
            BankTransaction.currency == payment.currency,
            BankTransaction.received_at >= window_start,
        )
        .order_by(BankTransaction.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )).all()

    strong = [t for t in candidates if _identity_matches(payment, t)]
    if not strong:
        return  # nothing convincing yet; stays PENDING for the admin or a later notification

    order = await lock_row(db, Order, payment.order_id)
    if len(strong) > 1:
        payment.status = PaymentStatus.NEEDS_REVIEW
        payment.review_reason = (
            f"{len(strong)} bank transactions match this claim (same amount, account and name); "
            "an admin must choose the right one"
        )
        return
    await _apply_and_assign(db, payment, strong[0], order, _problems(payment, strong[0], order))


# ------------------------------------------------------------------ device ingestion
async def _match_waiting_wallet_deposits(
    db: AsyncSession,
    reference: str,
    *,
    allow_review_retry: bool = False,
) -> None:
    """Retry pending claims; optionally recheck linked review claims after evidence enrichment."""
    from sqlalchemy import exists

    linked_review_evidence = exists().where(
        BankTransaction.wallet_deposit_id == WalletDeposit.id,
        BankTransaction.status == BankTransactionStatus.REVIEW,
    )

    statuses = [WalletDepositStatus.PENDING]
    if allow_review_retry:
        statuses.append(WalletDepositStatus.NEEDS_REVIEW)

    waiting = (await db.scalars(
        select(WalletDeposit.id)
        .where(
            WalletDeposit.status.in_(statuses),
            WalletDeposit.claimed_reference == reference,
            (
                WalletDeposit.status == WalletDepositStatus.PENDING
                if not allow_review_retry
                else (
                    (WalletDeposit.status == WalletDepositStatus.PENDING)
                    | (
                        (WalletDeposit.status == WalletDepositStatus.NEEDS_REVIEW)
                        & linked_review_evidence
                    )
                )
            ),
        )
        .order_by(WalletDeposit.created_at)
    )).all()

    for deposit_id in waiting:
        await match_wallet_deposit(
            db,
            deposit_id,
            allow_review_retry=allow_review_retry,
        )
        await db.commit()


async def ingest_transaction(
    db: AsyncSession,
    device: Device,
    payload: BankTransactionIn,
    *,
    cbe_evidence: dict | None = None,
) -> tuple[BankTransaction, bool]:
    reference = normalize_reference(payload.reference)
    tx = BankTransaction(
        device_id=device.id,
        receiving_account_id=(
            cbe_evidence.get("receiving_account_id")
            if cbe_evidence is not None
            else device.receiving_account_id
        ),
        method=payload.method,
        reference=reference,
        amount=payload.amount,
        currency=payload.currency.upper(),
        sender_name=payload.sender_name,
        sender_phone=payload.sender_phone,
        sender_account_hint=payload.sender_account_hint,
        received_at=payload.received_at,
        occurred_at=payload.occurred_at,
        raw_message=payload.raw_message,
        source_receipt_id=cbe_evidence.get("source_receipt_id") if cbe_evidence else None,
        cbe_status=cbe_evidence.get("cbe_status") if cbe_evidence else None,
        cbe_verified=cbe_evidence.get("cbe_verified") if cbe_evidence else None,
        cbe_credit_account_hint=(
            cbe_evidence.get("cbe_credit_account_hint") if cbe_evidence else None
        ),
        cbe_recipient_matches=(
            cbe_evidence.get("cbe_recipient_matches") if cbe_evidence else None
        ),
        admin_note=cbe_evidence.get("admin_note") if cbe_evidence else None,
    )
    db.add(tx)
    try:
        await db.commit()  # store the evidence FIRST, independent of any matching outcome
    except IntegrityError:
        await db.rollback()
        existing = await db.scalar(
            select(BankTransaction)
            .where(
                BankTransaction.method == payload.method,
                BankTransaction.reference == reference,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if existing is None:
            raise
        if existing.amount != payload.amount or existing.currency != payload.currency.upper():
            raise HTTPException(409, "A transaction with this reference exists with a different amount or currency")

        enriched = False
        incoming_receipt_id = (
            cbe_evidence.get("source_receipt_id") if cbe_evidence else None
        )

        if incoming_receipt_id:
            if "receiving_account_id" in cbe_evidence:
                incoming_receiving_account_id = cbe_evidence["receiving_account_id"]
                if existing.receiving_account_id != incoming_receiving_account_id:
                    existing.receiving_account_id = incoming_receiving_account_id
                    enriched = True

            if (
                existing.source_receipt_id is not None
                and existing.source_receipt_id != incoming_receipt_id
            ):
                raise HTTPException(
                    409,
                    "Conflicting CBE receipt evidence for this transaction reference",
                )

            evidence_fields = (
                "cbe_status",
                "cbe_verified",
                "cbe_credit_account_hint",
                "cbe_recipient_matches",
            )

            can_upgrade_verification = (
                cbe_evidence.get("cbe_status") == "COMPLETED"
                and cbe_evidence.get("cbe_verified") is True
                and cbe_evidence.get("cbe_recipient_matches") is True
                and existing.cbe_recipient_matches is not False
                and existing.cbe_status in (None, "PENDING")
                and existing.cbe_verified in (None, False)
            )

            for field in evidence_fields:
                old_value = getattr(existing, field)
                new_value = cbe_evidence.get(field)
                if old_value is not None and new_value is not None and old_value != new_value:
                    allowed_upgrade = (
                        can_upgrade_verification
                        and (
                            (field == "cbe_status" and old_value == "PENDING" and new_value == "COMPLETED")
                            or (field == "cbe_verified" and old_value is False and new_value is True)
                        )
                    )
                    if not allowed_upgrade:
                        raise HTTPException(
                            409,
                            f"Conflicting CBE receipt evidence: {field}",
                        )

            if existing.source_receipt_id is None:
                existing.source_receipt_id = incoming_receipt_id
                enriched = True

            for field in evidence_fields:
                old_value = getattr(existing, field)
                new_value = cbe_evidence.get(field)
                if (
                    (old_value is None and new_value is not None)
                    or (
                        can_upgrade_verification
                        and (
                            (field == "cbe_status" and old_value == "PENDING" and new_value == "COMPLETED")
                            or (field == "cbe_verified" and old_value is False and new_value is True)
                        )
                    )
                ):
                    setattr(existing, field, new_value)
                    enriched = True

            incoming_admin_note = cbe_evidence.get("admin_note")
            if can_upgrade_verification and incoming_admin_note is None:
                if existing.admin_note is not None:
                    existing.admin_note = None
                    enriched = True
            elif incoming_admin_note and existing.admin_note != incoming_admin_note:
                existing.admin_note = incoming_admin_note
                enriched = True

        if enriched:
            await db.commit()

            waiting = (await db.scalars(
                select(Payment.id)
                .where(
                    Payment.status == PaymentStatus.PENDING,
                    Payment.claimed_reference == reference,
                    Payment.method == existing.method,
                )
                .order_by(Payment.created_at)
            )).all()

            for payment_id in waiting:
                await match_payment(db, payment_id)
                await db.commit()

            await _match_waiting_wallet_deposits(
                db,
                reference,
                allow_review_retry=True,
            )
            await db.refresh(existing)

        return existing, True  # duplicate delivery; receipt evidence may have been enriched

    # Claims that could be waiting for this evidence.
    waiting = (await db.scalars(
        select(Payment.id)
        .where(
            Payment.status == PaymentStatus.PENDING,
            or_(
                # same id on ANY method (a customer may have picked the wrong one)
                Payment.claimed_reference == reference,
                # bank transfers without an id: same method, amount and currency
                and_(
                    Payment.method == tx.method,
                    Payment.claimed_reference.is_(None),
                    Payment.amount == tx.amount,
                    Payment.currency == tx.currency,
                ),
            ),
        )
        .order_by(Payment.created_at)
    )).all()
    for payment_id in waiting:
        await match_payment(db, payment_id)
        await db.commit()

    await _match_waiting_wallet_deposits(db, reference)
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
        method_mismatch = (
            getattr(tx.method, "value", tx.method)
            != getattr(payment.method, "value", payment.method)
        )
        if method_mismatch:
            if not can_override:
                raise HTTPException(
                    403,
                    "Approving a transaction from a different payment method requires payments:override permission",
                )
            if not note or len(note.strip()) < 5:
                raise HTTPException(
                    400,
                    "A note (min 5 characters) is required to override a payment-method mismatch",
                )

        if getattr(tx.method, "value", tx.method) == "bank_transfer":
            if tx.cbe_recipient_matches is False:
                if not can_override:
                    raise HTTPException(
                        403,
                        "A confirmed CBE receiving-account mismatch requires payments:override permission",
                    )
                if not note or len(note.strip()) < 5:
                    raise HTTPException(
                        400,
                        "A note (min 5 characters) is required to override a CBE receiving-account mismatch",
                    )
            elif tx.cbe_verified is not True or tx.cbe_recipient_matches is not True:
                if not note or len(note.strip()) < 5:
                    raise HTTPException(
                        400,
                        "A note (min 5 characters) is required when CBE receipt evidence is incomplete or unverified",
                    )

        if (tx.amount != payment.amount or tx.currency != payment.currency) and not (note and note.strip()):
            raise HTTPException(400, "A note is required when approving an amount mismatch")
        payment.verification_method = (
            VerificationMethod.OVERRIDE if method_mismatch else VerificationMethod.MANUAL
        )
        tx.status = BankTransactionStatus.MATCHED
        tx.payment_id = payment.id
        tx.matched_at = now

    is_late_order = order.status == OrderStatus.EXPIRED
    if is_late_order:
        await restore_expired_order_discount(db, order, payment.id)
        from app.services.inventory import commit_late_order_inventory
        await commit_late_order_inventory(db, order)
    else:
        from app.services.inventory import commit_order_inventory
        await commit_order_inventory(db, order)
    payment.status = PaymentStatus.VERIFIED
    payment.admin_note = note
    payment.reviewed_by = admin.id
    payment.reviewed_at = now
    payment.verified_at = now
    order.status = OrderStatus.PAID
    await settle_order_discount(
        db,
        order,
        payment.id if is_late_order else None,
    )
    await assign_paid_order(db, order)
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

    if order.status in (
        OrderStatus.PENDING_PAYMENT,
        OrderStatus.PAYMENT_SUBMITTED,
        OrderStatus.EXPIRED,
    ):
        from app.services.inventory import release_order_inventory

        order.status = OrderStatus.CANCELLED
        await release_order_inventory(db, order)
        await release_order_discount(db, order, payment_id=payment.id)

    await db.commit()
    return payment
