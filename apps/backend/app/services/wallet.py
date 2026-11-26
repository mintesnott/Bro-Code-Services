from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.wallet import (
    WalletAccount,
    WalletTransaction,
    WalletTransactionType,
)

_CENT = Decimal("0.01")
_CREDIT_TYPES = {
    WalletTransactionType.CREDIT,
    WalletTransactionType.REFUND,
}


def _validated_amount(value: Decimal) -> Decimal:
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        raise HTTPException(422, "Wallet amount must be a valid decimal.")

    if not amount.is_finite() or amount <= 0 or amount != amount.quantize(_CENT):
        raise HTTPException(422, "Wallet amount must be positive and have at most two decimal places.")

    if amount > Decimal("9999999999.99"):
        raise HTTPException(422, "Wallet amount exceeds the supported limit.")

    return amount


async def get_or_create_wallet_account(
    db: AsyncSession,
    customer_id,
    currency: str = "ETB",
) -> WalletAccount:
    """Create a customer's currency wallet safely under concurrent requests."""
    normalized_currency = currency.strip().upper()
    if len(normalized_currency) != 3:
        raise HTTPException(422, "Invalid wallet currency.")

    statement = (
        insert(WalletAccount)
        .values(customer_id=customer_id, currency=normalized_currency)
        .on_conflict_do_nothing(
            index_elements=["customer_id", "currency"],
        )
    )
    await db.execute(statement)

    account = await db.scalar(
        select(WalletAccount)
        .where(
            WalletAccount.customer_id == customer_id,
            WalletAccount.currency == normalized_currency,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if account is None:
        raise HTTPException(409, "Could not create or retrieve the wallet account.")

    return account


async def post_wallet_transaction(
    db: AsyncSession,
    *,
    wallet_account_id,
    transaction_type: WalletTransactionType,
    amount: Decimal,
    idempotency_key: str,
    source_type: str,
    source_id=None,
    note: str | None = None,
    created_by=None,
) -> WalletTransaction:
    """Apply one atomic ledger entry. The caller owns commit/rollback.

    CREDIT and REFUND increase the balance; DEBIT decreases it.
    ADJUSTMENT is intentionally excluded until an explicit signed adjustment
    contract is introduced.
    """
    amount = _validated_amount(amount)

    if transaction_type not in (
        WalletTransactionType.CREDIT,
        WalletTransactionType.DEBIT,
        WalletTransactionType.REFUND,
    ):
        raise HTTPException(422, "Unsupported wallet transaction type.")

    key = (idempotency_key or "").strip()
    if not key or len(key) > 150:
        raise HTTPException(422, "A valid wallet idempotency key is required.")

    source = (source_type or "").strip()
    if not source or len(source) > 30:
        raise HTTPException(422, "A valid wallet transaction source is required.")

    async def existing_entry():
        return await db.scalar(
            select(WalletTransaction).where(
                WalletTransaction.idempotency_key == key
            )
        )

    async def replay_or_conflict(existing):
        if existing is None:
            return None
        same_request = (
            existing.wallet_account_id == wallet_account_id
            and existing.transaction_type == transaction_type
            and existing.amount == amount
            and existing.source_type == source
            and existing.source_id == source_id
        )
        if not same_request:
            raise HTTPException(
                409,
                "This idempotency key has already been used for a different wallet transaction.",
            )
        return existing

    replay = await replay_or_conflict(await existing_entry())
    if replay is not None:
        return replay

    account = await db.scalar(
        select(WalletAccount)
        .where(WalletAccount.id == wallet_account_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if account is None:
        raise HTTPException(404, "Wallet account not found.")

    # Recheck after acquiring the account lock. This serializes concurrent
    # requests for the same wallet before they can change its balance.
    replay = await replay_or_conflict(await existing_entry())
    if replay is not None:
        return replay

    if transaction_type in _CREDIT_TYPES:
        new_balance = account.balance + amount
    else:
        if account.balance < amount:
            raise HTTPException(409, "Insufficient wallet balance.")
        new_balance = account.balance - amount

    if new_balance > Decimal("9999999999.99"):
        raise HTTPException(409, "Wallet balance would exceed the supported limit.")

    account.balance = new_balance
    transaction = WalletTransaction(
        wallet_account_id=account.id,
        transaction_type=transaction_type,
        amount=amount,
        balance_after=new_balance,
        currency=account.currency,
        source_type=source,
        source_id=source_id,
        idempotency_key=key,
        note=note,
        created_by=created_by,
    )
    db.add(transaction)

    # Flush both changes together; the caller decides whether to commit.
    await db.flush()
    return transaction
