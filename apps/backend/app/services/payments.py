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
    PaymentMethod,
    PaymentProvider,
    PaymentStatus,
    PaymentTransactionIdentity,
    PaymentTransactionReference,
    PaymentTransactionReferenceSource,
    ReceivingAccount,
    VerificationMethod,
    WalletDeposit,
    WalletDepositStatus,
)
from app.models.order import OrderItem
from app.models.payment_evidence import (
    PaymentEvidence,
    PaymentEvidenceSource,
    PaymentEvidenceStatus,
)
from app.schemas.order import PaymentClaimIn
from app.schemas.payment import BankTransactionIn
from app.services.admin_assignments import assign_paid_order
from app.services.cbe_receipts import CBEReceipt, match_cbe_recipient
from app.services.orders import expire_if_due, lock_row, now_utc
from app.services.public_activity import enqueue_public_activity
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
async def _enqueue_payment_received(
    db: AsyncSession,
    payment: Payment,
    order: Order,
) -> None:
    order_items = list(
        await db.scalars(
            select(OrderItem).where(OrderItem.order_id == order.id)
        )
    )
    await enqueue_public_activity(
        db,
        f"payment_received:{payment.id}",
        "payment_received",
        order_number=order.order_number,
        product_names=[item.product_name for item in order_items],
        amount=order.total_amount,
        currency=order.currency,
    )


async def submit_claim(
    db: AsyncSession,
    order: Order,
    payload: PaymentClaimIn,
    *,
    cbe_receipt: CBEReceipt | None = None,
    receipt_input: str | None = None,
) -> Payment:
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

    if cbe_receipt is not None:
        await db.flush()
        await _apply_cbe_receipt(
            db,
            payment,
            order,
            cbe_receipt,
            receipt_input,
        )
        await db.commit()
        await db.refresh(payment)
        return payment

    await db.commit()
    await match_payment(db, payment.id)  # the notification may already be waiting
    await db.commit()
    await db.refresh(payment)
    return payment


async def _apply_cbe_receipt(
    db: AsyncSession,
    payment: Payment,
    order: Order,
    receipt: CBEReceipt,
    receipt_input: str | None,
) -> None:
    """Reconcile an independently verified CBE receipt without fabricating device SMS."""
    from app.services.inventory import commit_order_inventory

    problems: list[str] = []

    if receipt.status != "COMPLETED":
        problems.append("CBE receipt transaction is not completed")
    if receipt.currency.upper() != payment.currency.upper():
        problems.append("CBE receipt currency does not match the order")
    if receipt.amount_credited != payment.amount:
        problems.append("CBE credited amount does not match the order")

    accounts = (
        await db.scalars(
            select(ReceivingAccount).where(
                ReceivingAccount.method == payment.method,
                ReceivingAccount.is_active.is_(True),
            )
        )
    ).all()
    matching_accounts = [
        account
        for account in accounts
        if match_cbe_recipient(
            receipt.credit_account,
            receipt.credit_account_holder,
            account.account_number,
            account.account_name,
        )
    ]

    matched_account = matching_accounts[0] if len(matching_accounts) == 1 else None
    if len(matching_accounts) == 0:
        problems.append("CBE receipt recipient could not be matched to an active store account")
    elif len(matching_accounts) > 1:
        problems.append("CBE receipt recipient matches multiple active store accounts")

    if (
        matched_account is not None
        and payment.receiving_account_id is not None
        and payment.receiving_account_id != matched_account.id
    ):
        problems.append("CBE receipt was credited to a different receiving account")

    if matched_account is not None and payment.receiving_account_id is None:
        payment.receiving_account_id = matched_account.id

    if receipt.occurred_at is None:
        problems.append("CBE receipt does not contain a transaction timestamp")
    elif receipt.occurred_at < (
        order.created_at - timedelta(minutes=settings.RECEIVED_AT_TOLERANCE_MINUTES)
    ):
        problems.append("CBE transaction occurred before the order was created")

    if order.status not in AUTO_VERIFIABLE_ORDER_STATUSES:
        problems.append(f"The order is {order.status.value}")
    if payment.amount > settings.AUTO_VERIFY_MAX_AMOUNT:
        problems.append(
            f"Amount exceeds the automatic verification limit of "
            f"{settings.AUTO_VERIFY_MAX_AMOUNT} {payment.currency}"
        )

    reference = normalize_reference(receipt.transaction_id)
    identity = await db.scalar(
        select(PaymentTransactionIdentity)
        .where(
            PaymentTransactionIdentity.provider == PaymentProvider.CBE_BANK,
            PaymentTransactionIdentity.normalized_reference == reference,
        )
        .with_for_update()
    )

    if identity is None:
        identity = PaymentTransactionIdentity(
            provider=PaymentProvider.CBE_BANK,
            normalized_reference=reference,
            amount=receipt.amount_credited,
            currency=receipt.currency.upper(),
            recipient_account=(
                matched_account.account_number if matched_account is not None else None
            ),
            occurred_at=receipt.occurred_at,
            payment_id=payment.id,
        )
        db.add(identity)
        await db.flush()
    else:
        if identity.amount != receipt.amount_credited:
            problems.append("Transaction reference has a conflicting amount")
        if identity.currency.upper() != receipt.currency.upper():
            problems.append("Transaction reference has a conflicting currency")
        if (
            identity.recipient_account
            and matched_account is not None
            and "".join(c for c in identity.recipient_account if c.isdigit())
            != "".join(c for c in matched_account.account_number if c.isdigit())
        ):
            problems.append("Transaction reference is associated with another receiving account")
        if identity.payment_id not in (None, payment.id):
            problems.append("This transaction is already allocated to another order payment")
        if identity.wallet_deposit_id is not None:
            problems.append("This transaction is already allocated to a wallet deposit")

        if identity.payment_id is None and identity.wallet_deposit_id is None:
            identity.payment_id = payment.id
        if identity.recipient_account is None and matched_account is not None:
            identity.recipient_account = matched_account.account_number
        if identity.occurred_at is None:
            identity.occurred_at = receipt.occurred_at

    provider_reference = await db.scalar(
        select(PaymentTransactionReference)
        .where(
            PaymentTransactionReference.provider == PaymentProvider.CBE_BANK,
            PaymentTransactionReference.normalized_reference == reference,
        )
        .with_for_update()
    )
    if provider_reference is None:
        db.add(
            PaymentTransactionReference(
                transaction_identity_id=identity.id,
                provider=PaymentProvider.CBE_BANK,
                normalized_reference=reference,
                source=PaymentTransactionReferenceSource.PROVIDER_RECEIPT,
            )
        )
    elif provider_reference.transaction_identity_id != identity.id:
        problems.append("Transaction reference is linked to a different canonical identity")

    matching_sms = (
        await db.scalars(
            select(BankTransaction)
            .where(
                (BankTransaction.transaction_identity_id == identity.id)
                | (
                    (BankTransaction.method == PaymentMethod.BANK_TRANSFER)
                    & (BankTransaction.reference == reference)
                )
            )
            .with_for_update()
        )
    ).all()

    for tx in matching_sms:
        if tx.amount != receipt.amount_credited:
            problems.append("Android SMS reports a conflicting transaction amount")
        if tx.currency.upper() != receipt.currency.upper():
            problems.append("Android SMS reports a conflicting transaction currency")
        if tx.cbe_status and tx.cbe_status.upper() != "COMPLETED":
            problems.append("Matching Android SMS reports a non-completed CBE transaction")
        if tx.cbe_recipient_matches is False:
            problems.append("Matching Android SMS confirms a different store recipient")
        if tx.admin_note and (
            "CBE sender account does not match the SMS sender account" in tx.admin_note
            or "CBE sender name does not match the SMS sender name" in tx.admin_note
        ):
            problems.append("Matching Android SMS reports sender details that conflict with its CBE receipt")
        if (
            matched_account is not None
            and tx.receiving_account_id is not None
            and tx.receiving_account_id != matched_account.id
        ):
            problems.append("Android SMS is associated with a different receiving account")
        if getattr(tx.status, "value", tx.status) == "ignored":
            problems.append("Matching Android SMS was dismissed by an admin")
        if tx.payment_id not in (None, payment.id):
            problems.append("Matching Android SMS is allocated to another order payment")
        if tx.wallet_deposit_id is not None:
            problems.append("Matching Android SMS is allocated to a wallet deposit")

    evidence = PaymentEvidence(
        payment_id=payment.id,
        transaction_identity_id=identity.id,
        source=PaymentEvidenceSource.CUSTOMER_LINK,
        provider=PaymentProvider.CBE_BANK,
        submitted_url=(
            f"https://mbreciept.cbe.com.et/{receipt.receipt_id}"
            if receipt_input and "mbreciept.cbe.com.et" in receipt_input.lower()
            else None
        ),
        normalized_reference=reference,
        verification_status=(
            PaymentEvidenceStatus.REVIEW_REQUIRED
            if problems
            else PaymentEvidenceStatus.VERIFIED
        ),
        verified_amount=receipt.amount_credited,
        verified_currency=receipt.currency.upper(),
        verified_recipient=(
            matched_account.account_number if matched_account is not None else receipt.credit_account
        ),
        verified_occurred_at=receipt.occurred_at,
        verification_details={
            "receipt_id": receipt.receipt_id,
            "status": receipt.status,
            "credit_account": receipt.credit_account,
            "credit_account_holder": receipt.credit_account_holder,
            "debit_account": receipt.debit_account,
            "debit_account_holder": receipt.debit_account_holder,
        },
        review_reason="; ".join(problems) if problems else None,
        is_current=True,
        verified_at=now_utc() if not problems else None,
    )
    db.add(evidence)

    if problems:
        payment.status = PaymentStatus.NEEDS_REVIEW
        payment.review_reason = "; ".join(problems)
        return

    now = now_utc()
    payment.status = PaymentStatus.VERIFIED
    payment.verification_method = VerificationMethod.AUTO
    payment.verified_at = now
    payment.review_reason = None
    order.status = OrderStatus.PAID

    await commit_order_inventory(db, order)
    await settle_order_discount(db, order)
    await assign_paid_order(db, order)
    await _enqueue_payment_received(db, payment, order)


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
        await _enqueue_payment_received(db, payment, order)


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


async def _link_transaction_identity(
    db: AsyncSession,
    tx: BankTransaction,
) -> PaymentTransactionIdentity:
    provider_by_method = {
        "bank_transfer": PaymentProvider.CBE_BANK,
        "cbe_birr": PaymentProvider.CBE_BIRR,
        "telebirr": PaymentProvider.TELEBIRR,
    }
    method_value = getattr(tx.method, "value", tx.method)
    provider = provider_by_method.get(method_value)
    if provider is None:
        raise HTTPException(422, "Unsupported transaction provider")

    identity = await db.scalar(
        select(PaymentTransactionIdentity)
        .where(
            PaymentTransactionIdentity.provider == provider,
            PaymentTransactionIdentity.normalized_reference == tx.reference,
        )
        .with_for_update()
    )

    receiving_account = (
        await db.get(ReceivingAccount, tx.receiving_account_id)
        if tx.receiving_account_id is not None
        else None
    )
    recipient_account = (
        receiving_account.account_number if receiving_account is not None else None
    )

    if identity is None:
        identity = PaymentTransactionIdentity(
            provider=provider,
            normalized_reference=tx.reference,
            amount=tx.amount,
            currency=tx.currency.upper(),
            recipient_account=recipient_account,
            occurred_at=tx.occurred_at,
        )
        db.add(identity)
        await db.flush()
    else:
        if (
            identity.amount != tx.amount
            or identity.currency.upper() != tx.currency.upper()
        ):
            raise HTTPException(
                409,
                "This transaction reference conflicts with previously verified transaction details",
            )

        if identity.recipient_account and recipient_account:
            existing_digits = "".join(
                char for char in identity.recipient_account if char.isdigit()
            )
            incoming_digits = "".join(
                char for char in recipient_account if char.isdigit()
            )
            if existing_digits != incoming_digits:
                raise HTTPException(
                    409,
                    "This transaction reference is associated with a different receiving account",
                )
        elif identity.recipient_account is None and recipient_account:
            identity.recipient_account = recipient_account

        if identity.occurred_at is None and tx.occurred_at is not None:
            identity.occurred_at = tx.occurred_at

    reference = await db.scalar(
        select(PaymentTransactionReference).where(
            PaymentTransactionReference.provider == provider,
            PaymentTransactionReference.normalized_reference == tx.reference,
        )
    )
    if reference is None:
        db.add(
            PaymentTransactionReference(
                transaction_identity_id=identity.id,
                provider=provider,
                normalized_reference=tx.reference,
                source=PaymentTransactionReferenceSource.DEVICE_SMS,
            )
        )
        await db.flush()
    elif reference.transaction_identity_id != identity.id:
        raise HTTPException(
            409,
            "This transaction reference is already linked to a different transaction identity",
        )

    tx.transaction_identity_id = identity.id
    return identity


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
        await db.flush()
        await _link_transaction_identity(db, tx)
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

        identity_was_missing = existing.transaction_identity_id is None
        await _link_transaction_identity(db, existing)
        if enriched or identity_was_missing:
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
    await _enqueue_payment_received(db, payment, order)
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

    order_items = list(
        await db.scalars(
            select(OrderItem).where(OrderItem.order_id == order.id)
        )
    )
    product_names = [item.product_name for item in order_items]

    await enqueue_public_activity(
        db,
        f"payment_verification_failed:{payment.id}",
        "payment_verification_failed",
        order_number=order.order_number,
        product_names=product_names,
        amount=order.total_amount,
        currency=order.currency,
    )

    if order.status in (
        OrderStatus.PENDING_PAYMENT,
        OrderStatus.PAYMENT_SUBMITTED,
        OrderStatus.EXPIRED,
    ):
        from app.services.inventory import release_order_inventory

        order.status = OrderStatus.CANCELLED
        await release_order_inventory(db, order)
        await release_order_discount(db, order, payment_id=payment.id)
        await enqueue_public_activity(
            db,
            f"order_cancelled:{order.id}",
            "order_cancelled",
            order_number=order.order_number,
            product_names=product_names,
            amount=order.total_amount,
            currency=order.currency,
        )

    await db.commit()
    return payment
