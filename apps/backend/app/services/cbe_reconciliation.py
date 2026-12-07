"""Shared verification for independently fetched CBE bank receipts."""

from dataclasses import dataclass
from datetime import datetime, timedelta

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
)
from app.services.cbe_receipts import CBEReceipt, match_cbe_recipient
from app.services.sms_parser import normalize_reference


@dataclass
class CBEReconciliationResult:
    reference: str
    identity: PaymentTransactionIdentity
    matched_account: ReceivingAccount | None
    matching_sms: list[BankTransaction]
    problems: list[str]


async def verify_cbe_transaction(
    db: AsyncSession,
    receipt: CBEReceipt,
    *,
    expected_amount,
    expected_currency: str,
    claimed_at: datetime,
    receiving_account_id,
    funding_target: str,
    funding_target_id,
    max_auto_amount,
) -> CBEReconciliationResult:
    """Validate a CBE receipt and its canonical transaction without allocating it."""
    problems: list[str] = []

    if receipt.status.upper() != "COMPLETED":
        problems.append("CBE receipt transaction is not completed")
    if receipt.currency.upper() != expected_currency.upper():
        problems.append("CBE receipt currency does not match the expected currency")
    if receipt.amount_credited != expected_amount:
        problems.append("CBE credited amount does not match the expected amount")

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
        and receiving_account_id is not None
        and receiving_account_id != matched_account.id
    ):
        problems.append("CBE receipt was credited to a different receiving account")

    if receipt.occurred_at is None:
        problems.append("CBE receipt does not contain a transaction timestamp")
    elif receipt.occurred_at < (
        claimed_at - timedelta(minutes=settings.RECEIVED_AT_TOLERANCE_MINUTES)
    ):
        problems.append("CBE transaction occurred before the funding claim was created")

    if expected_amount > max_auto_amount:
        problems.append(
            f"Amount exceeds the automatic verification limit of "
            f"{max_auto_amount} {expected_currency}"
        )

    reference = normalize_reference(receipt.transaction_id)
    if not reference:
        raise ValueError("CBE receipt has no valid transaction reference.")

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

        allocated_id = (
            identity.payment_id if funding_target == "payment" else identity.wallet_deposit_id
        )
        other_allocated_id = (
            identity.wallet_deposit_id if funding_target == "payment" else identity.payment_id
        )
        if allocated_id not in (None, funding_target_id):
            if funding_target == "wallet_deposit":
                problems.append("This transaction is already allocated to another wallet deposit")
            else:
                problems.append("This transaction is already allocated to another order payment")
        if other_allocated_id is not None:
            if funding_target == "wallet_deposit":
                problems.append("This transaction is already allocated to an order payment")
            else:
                problems.append("This transaction is already allocated to a wallet deposit")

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

    if len(matching_sms) > 1:
        problems.append("Multiple Android SMS records match this CBE transaction")

    for tx in matching_sms:
        if tx.transaction_identity_id not in (None, identity.id):
            problems.append(
                "Matching Android SMS is linked to a different canonical transaction identity"
            )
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
            problems.append(
                "Matching Android SMS reports sender details that conflict with its CBE receipt"
            )
        if (
            matched_account is not None
            and tx.receiving_account_id is not None
            and tx.receiving_account_id != matched_account.id
        ):
            problems.append("Android SMS is associated with a different receiving account")
        if tx.status == BankTransactionStatus.IGNORED:
            problems.append("Matching Android SMS was dismissed by an admin")
        if funding_target == "payment":
            if tx.payment_id not in (None, funding_target_id):
                problems.append("Matching Android SMS is allocated to another order payment")
            if tx.wallet_deposit_id is not None:
                problems.append("Matching Android SMS is allocated to a wallet deposit")
        else:
            if tx.payment_id is not None:
                problems.append("Matching Android SMS is allocated to an order payment")
            if tx.wallet_deposit_id not in (None, funding_target_id):
                problems.append("Matching Android SMS is allocated to another wallet deposit")
            if (
                tx.status not in (BankTransactionStatus.UNMATCHED, BankTransactionStatus.MATCHED)
                and tx.wallet_deposit_id != funding_target_id
            ):
                problems.append("Matching Android SMS is not available for wallet matching")

    return CBEReconciliationResult(
        reference=reference,
        identity=identity,
        matched_account=matched_account,
        matching_sms=list(matching_sms),
        problems=problems,
    )
