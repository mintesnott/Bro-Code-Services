from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.customer import Customer
from app.models.wallet import WalletAccount, WalletTransaction
from app.models.wallet_transaction_notification import (
    WalletTransactionNotificationOutbox,
)

ALLOWED_EVENT_TYPES = frozenset({"wallet_debited", "wallet_refunded"})


async def enqueue_wallet_transaction_notification(
    db: AsyncSession,
    transaction: WalletTransaction,
    event_type: str,
) -> None:
    """Queue a customer notification in the caller's financial transaction."""
    if event_type not in ALLOWED_EVENT_TYPES:
        raise ValueError(f"Unsupported wallet transaction event: {event_type}")

    telegram_id = await db.scalar(
        select(Customer.telegram_id)
        .join(WalletAccount, WalletAccount.customer_id == Customer.id)
        .where(WalletAccount.id == transaction.wallet_account_id)
    )

    if telegram_id is None:
        return

    statement = (
        insert(WalletTransactionNotificationOutbox)
        .values(
            wallet_transaction_id=transaction.id,
            event_type=event_type,
            recipient_telegram_id=telegram_id,
        )
        .on_conflict_do_nothing(
            constraint="uq_wallet_transaction_notification_event_recipient"
        )
    )
    await db.execute(statement)
