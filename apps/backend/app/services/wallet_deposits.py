import uuid
from datetime import timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import (
    BankTransaction,
    BankTransactionStatus,
    PaymentMethod,
    PaymentProvider,
    PaymentTransactionIdentity,
    PaymentTransactionReference,
    PaymentTransactionReferenceSource,
    ReceivingAccount,
    VerificationMethod,
    WalletDeposit,
    WalletDepositStatus,
    WalletTransactionType,
)
from app.models.payment_evidence import (
    PaymentEvidence,
    PaymentEvidenceSource,
    PaymentEvidenceStatus,
)
from app.services.cbe_receipts import CBEReceipt, match_cbe_recipient
from app.services.orders import lock_row, now_utc
from app.services.sms_parser import normalize_reference
from app.services.wallet import (
    _validated_amount,
    get_or_create_wallet_account,
    post_wallet_transaction,
)
from app.services.wallet_notifications import enqueue_wallet_deposit_notifications


async def create_wallet_deposit(
    db: AsyncSession,
    *,
    customer_id: uuid.UUID,
    amount: Decimal,
    method: PaymentMethod,
    receiving_account_id: uuid.UUID | None = None,
    claimed_reference: str | None = None,
    payer_name: str | None = None,
    payer_phone: str | None = None,
    payer_account: str | None = None,
    proof_url: str | None = None,
) -> WalletDeposit:
    """Create a customer deposit claim. This does not credit the wallet."""
    if method not in (PaymentMethod.TELEBIRR, PaymentMethod.BANK_TRANSFER):
        raise HTTPException(
            400,
            "Wallet deposits support Telebirr and CBE Bank Transfer only.",
        )

    amount = _validated_amount(amount)

    reference = normalize_reference(claimed_reference) if claimed_reference else None
    if reference is not None and len(reference) > 100:
        raise HTTPException(422, "That transaction reference is too long.")

    if receiving_account_id is not None:
        account = await db.get(ReceivingAccount, receiving_account_id)
        if account is None or not account.is_active or account.method != method:
            raise HTTPException(
                422,
                "That receiving account is not available for the chosen payment method.",
            )

    deposit = WalletDeposit(
        customer_id=customer_id,
        amount=amount,
        currency="ETB",
        method=method,
        receiving_account_id=receiving_account_id,
        claimed_reference=reference,
        payer_name=(payer_name or "").strip() or None,
        payer_phone=(payer_phone or "").strip() or None,
        payer_account=(payer_account or "").strip() or None,
        proof_url=(proof_url or "").strip() or None,
    )
    db.add(deposit)
    await db.flush()
    return deposit


def _deposit_problems(
    deposit: WalletDeposit,
    tx: BankTransaction,
) -> list[str]:
    """Return reasons this evidence must not automatically credit a wallet."""
    problems: list[str] = []

    if tx.method == PaymentMethod.BANK_TRANSFER:
        if tx.cbe_verified is not True:
            problems.append("CBE receipt verification has not passed")
        if tx.cbe_recipient_matches is False:
            problems.append("CBE receipt confirms a different receiving account")
        elif tx.cbe_recipient_matches is not True:
            problems.append("CBE receiving account has not been confirmed")

    if tx.status == BankTransactionStatus.IGNORED:
        problems.append("The matching bank transaction was dismissed by an admin")
    elif tx.payment_id is not None:
        problems.append("This transaction is already linked to an order payment")
    elif tx.wallet_deposit_id is not None and tx.wallet_deposit_id != deposit.id:
        problems.append("This transaction is already linked to another wallet deposit")
    elif tx.status != BankTransactionStatus.UNMATCHED and tx.wallet_deposit_id != deposit.id:
        problems.append("This bank transaction is not available for wallet matching")

    if tx.amount != deposit.amount or tx.currency != deposit.currency:
        problems.append(
            f"Amount mismatch: expected {deposit.amount} {deposit.currency}, "
            f"received {tx.amount} {tx.currency}"
        )

    tolerance = timedelta(minutes=settings.RECEIVED_AT_TOLERANCE_MINUTES)
    if tx.received_at < deposit.created_at - tolerance:
        problems.append("The transaction was received before the deposit claim was created")

    if (
        deposit.receiving_account_id is not None
        and tx.receiving_account_id is not None
        and deposit.receiving_account_id != tx.receiving_account_id
    ):
        problems.append("The transaction arrived on a different receiving account")

    if deposit.amount > settings.AUTO_VERIFY_MAX_AMOUNT:
        problems.append(
            f"Amount exceeds the automatic verification limit of "
            f"{settings.AUTO_VERIFY_MAX_AMOUNT} {deposit.currency}"
        )

    return problems


async def _credit_verified_deposit(
    db: AsyncSession,
    deposit: WalletDeposit,
    tx: BankTransaction | None,
) -> None:
    """Credit exactly once, with optional independent Android SMS evidence."""
    if deposit.status == WalletDepositStatus.VERIFIED:
        return

    if tx is not None and tx.payment_id is not None:
        raise HTTPException(409, "This bank transaction already funds an order payment.")
    if tx is not None and tx.wallet_deposit_id not in (None, deposit.id):
        raise HTTPException(409, "This bank transaction funds another wallet deposit.")

    wallet = await get_or_create_wallet_account(
        db,
        deposit.customer_id,
        deposit.currency,
    )
    await post_wallet_transaction(
        db,
        wallet_account_id=wallet.id,
        transaction_type=WalletTransactionType.CREDIT,
        amount=deposit.amount,
        idempotency_key=f"wallet-deposit:{deposit.id}:credit",
        source_type="wallet_deposit",
        source_id=deposit.id,
        note=f"Verified wallet deposit {deposit.id}",
    )

    now = now_utc()
    deposit.status = WalletDepositStatus.VERIFIED
    deposit.verification_method = VerificationMethod.AUTO
    deposit.verified_at = now
    deposit.review_reason = None

    await enqueue_wallet_deposit_notifications(db, deposit)

    if tx is not None:
        tx.wallet_deposit_id = deposit.id
        tx.status = BankTransactionStatus.MATCHED
        tx.matched_at = now


async def match_wallet_deposit(
    db: AsyncSession,
    deposit_id: uuid.UUID,
    *,
    allow_review_retry: bool = False,
) -> None:
    """Match a pending deposit, or safely recheck its linked evidence after enrichment."""
    deposit = await lock_row(db, WalletDeposit, deposit_id)
    if deposit is None:
        return

    if deposit.status == WalletDepositStatus.NEEDS_REVIEW:
        if not allow_review_retry:
            return
        if deposit.reviewed_at is not None or deposit.reviewed_by is not None:
            return
    elif deposit.status != WalletDepositStatus.PENDING:
        return
    if not deposit.claimed_reference:
        return

    tx = await db.scalar(
        select(BankTransaction)
        .where(
            BankTransaction.method == deposit.method,
            BankTransaction.reference == deposit.claimed_reference,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    method_mismatch = False
    if tx is None:
        tx = await db.scalar(
            select(BankTransaction)
            .where(
                BankTransaction.reference == deposit.claimed_reference,
                BankTransaction.method != deposit.method,
            )
            .order_by(BankTransaction.id)
            .limit(1)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if tx is None:
            return
        method_mismatch = True

    if deposit.status == WalletDepositStatus.NEEDS_REVIEW and (
        tx.wallet_deposit_id != deposit.id
        or tx.status != BankTransactionStatus.REVIEW
    ):
        return

    problems = _deposit_problems(deposit, tx)
    if method_mismatch:
        problems.insert(
            0,
            f"Payment method mismatch: customer chose {deposit.method.value} "
            f"but transaction arrived as {tx.method.value}",
        )

    if problems:
        deposit.status = WalletDepositStatus.NEEDS_REVIEW
        deposit.review_reason = "; ".join(problems)

        # Attach only unclaimed evidence. Never steal evidence from an order payment.
        if (
            tx.status == BankTransactionStatus.UNMATCHED
            and tx.payment_id is None
            and tx.wallet_deposit_id is None
        ):
            tx.wallet_deposit_id = deposit.id
            tx.status = BankTransactionStatus.REVIEW
        return

    await _credit_verified_deposit(db, deposit, tx)


async def reconcile_cbe_wallet_deposit(
    db: AsyncSession,
    deposit_id: uuid.UUID,
    receipt: CBEReceipt,
    receipt_input: str,
) -> None:
    """Verify a wallet deposit from an independently fetched CBE receipt."""
    deposit = await lock_row(db, WalletDeposit, deposit_id)
    if deposit is None or deposit.status == WalletDepositStatus.VERIFIED:
        return
    if deposit.method != PaymentMethod.BANK_TRANSFER:
        raise HTTPException(400, "CBE receipts are only accepted for CBE Bank Transfer deposits.")

    problems: list[str] = []

    if receipt.status.upper() != "COMPLETED":
        problems.append("CBE receipt transaction is not completed")
    if receipt.currency.upper() != deposit.currency.upper():
        problems.append("CBE receipt currency does not match the deposit")
    if receipt.amount_credited != deposit.amount:
        problems.append("CBE credited amount does not match the deposit")

    accounts = (
        await db.scalars(
            select(ReceivingAccount).where(
                ReceivingAccount.method == PaymentMethod.BANK_TRANSFER,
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
    if not matching_accounts:
        problems.append("CBE receipt recipient could not be matched to an active store account")
    elif len(matching_accounts) > 1:
        problems.append("CBE receipt recipient matches multiple active store accounts")

    if (
        matched_account is not None
        and deposit.receiving_account_id is not None
        and deposit.receiving_account_id != matched_account.id
    ):
        problems.append("CBE receipt was credited to a different receiving account")

    if matched_account is not None and deposit.receiving_account_id is None:
        deposit.receiving_account_id = matched_account.id

    if receipt.occurred_at is None:
        problems.append("CBE receipt does not contain a transaction timestamp")
    elif receipt.occurred_at < (
        deposit.created_at - timedelta(minutes=settings.RECEIVED_AT_TOLERANCE_MINUTES)
    ):
        problems.append("CBE transaction occurred before the deposit claim was created")

    if deposit.amount > settings.AUTO_VERIFY_MAX_AMOUNT:
        problems.append(
            f"Amount exceeds the automatic verification limit of "
            f"{settings.AUTO_VERIFY_MAX_AMOUNT} {deposit.currency}"
        )

    reference = normalize_reference(receipt.transaction_id)
    if not reference:
        raise HTTPException(422, "CBE receipt has no valid transaction reference.")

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
        if identity.payment_id is not None:
            problems.append("This transaction is already allocated to an order payment")
        if identity.wallet_deposit_id not in (None, deposit.id):
            problems.append("This transaction is already allocated to another wallet deposit")

    provider_reference = await db.scalar(
        select(PaymentTransactionReference)
        .where(
            PaymentTransactionReference.provider == PaymentProvider.CBE_BANK,
            PaymentTransactionReference.normalized_reference == reference,
        )
        .with_for_update()
    )
    if (
        provider_reference is not None
        and provider_reference.transaction_identity_id != identity.id
    ):
        problems.append("Transaction reference is linked to a different canonical identity")
    elif provider_reference is None:
        db.add(
            PaymentTransactionReference(
                transaction_identity_id=identity.id,
                provider=PaymentProvider.CBE_BANK,
                normalized_reference=reference,
                source=PaymentTransactionReferenceSource.PROVIDER_RECEIPT,
            )
        )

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

    tx_to_link: BankTransaction | None = None
    if len(matching_sms) > 1:
        problems.append("Multiple Android SMS records match this CBE transaction")

    for tx in matching_sms:
        if tx.amount != receipt.amount_credited:
            problems.append("Android SMS reports a conflicting transaction amount")
        if tx.currency.upper() != receipt.currency.upper():
            problems.append("Android SMS reports a conflicting transaction currency")
        if tx.source_receipt_id and tx.source_receipt_id != receipt.receipt_id:
            problems.append("Matching Android SMS references a different CBE receipt")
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
        if tx.status == BankTransactionStatus.IGNORED:
            problems.append("Matching Android SMS was dismissed by an admin")
        if tx.payment_id is not None:
            problems.append("Matching Android SMS is allocated to an order payment")
        if tx.wallet_deposit_id not in (None, deposit.id):
            problems.append("Matching Android SMS is allocated to another wallet deposit")
        if (
            tx.status not in (BankTransactionStatus.UNMATCHED, BankTransactionStatus.MATCHED)
            and tx.wallet_deposit_id != deposit.id
        ):
            problems.append("Matching Android SMS is not available for wallet matching")
        tx_to_link = tx

    current_evidence = await db.scalar(
        select(PaymentEvidence)
        .where(
            PaymentEvidence.wallet_deposit_id == deposit.id,
            PaymentEvidence.source == PaymentEvidenceSource.CUSTOMER_LINK,
            PaymentEvidence.is_current.is_(True),
        )
        .with_for_update()
    )
    if current_evidence is not None:
        current_evidence.is_current = False

    evidence = PaymentEvidence(
        wallet_deposit_id=deposit.id,
        transaction_identity_id=identity.id,
        source=PaymentEvidenceSource.CUSTOMER_LINK,
        provider=PaymentProvider.CBE_BANK,
        submitted_url=f"https://mbreciept.cbe.com.et/{receipt.receipt_id}",
        normalized_reference=reference,
        verification_status=(
            PaymentEvidenceStatus.REVIEW_REQUIRED
            if problems
            else PaymentEvidenceStatus.VERIFIED
        ),
        verified_amount=receipt.amount_credited,
        verified_currency=receipt.currency.upper(),
        verified_recipient=(
            matched_account.account_number
            if matched_account is not None
            else receipt.credit_account
        ),
        verified_occurred_at=receipt.occurred_at,
        verification_details={
            "receipt_id": receipt.receipt_id,
            "status": receipt.status,
            "credit_account": receipt.credit_account,
            "credit_account_holder": receipt.credit_account_holder,
            "debit_account": receipt.debit_account,
            "debit_account_holder": receipt.debit_account_holder,
            "submitted_input": receipt_input[:500],
        },
        review_reason="; ".join(problems) if problems else None,
        is_current=True,
        verified_at=now_utc() if not problems else None,
    )
    db.add(evidence)

    if problems:
        deposit.status = WalletDepositStatus.NEEDS_REVIEW
        deposit.review_reason = "; ".join(problems)
        return

    if identity.payment_id is not None or identity.wallet_deposit_id not in (None, deposit.id):
        deposit.status = WalletDepositStatus.NEEDS_REVIEW
        deposit.review_reason = "Transaction identity is already allocated to another funding target"
        evidence.verification_status = PaymentEvidenceStatus.REVIEW_REQUIRED
        evidence.review_reason = deposit.review_reason
        evidence.verified_at = None
        return

    identity.wallet_deposit_id = deposit.id
    if identity.recipient_account is None and matched_account is not None:
        identity.recipient_account = matched_account.account_number
    if identity.occurred_at is None:
        identity.occurred_at = receipt.occurred_at

    if tx_to_link is not None:
        tx_to_link.transaction_identity_id = identity.id

    await _credit_verified_deposit(db, deposit, tx_to_link)
