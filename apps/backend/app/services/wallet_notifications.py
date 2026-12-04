from app.core.config import settings
from app.models.customer import Customer
from app.models.wallet_notification import WalletDepositNotificationOutbox


async def enqueue_wallet_deposit_notifications(db, deposit) -> None:
    """Queue verified-deposit notices in the caller's transaction."""
    customer = await db.get(Customer, deposit.customer_id)
    if customer is not None and customer.telegram_id is not None:
        db.add(
            WalletDepositNotificationOutbox(
                deposit_id=deposit.id,
                recipient_type="customer",
                event_type="customer_verified",
                recipient_telegram_id=customer.telegram_id,
            )
        )

    verification_method = getattr(
        deposit.verification_method,
        "value",
        deposit.verification_method,
    )
    if verification_method not in {"manual", "override"}:
        return

    admin_ids: set[int] = set()
    for raw_id in (settings.ADMIN_IDS or "").split(","):
        try:
            telegram_id = int(raw_id.strip())
        except (TypeError, ValueError):
            continue
        if telegram_id > 0:
            admin_ids.add(telegram_id)

    for telegram_id in sorted(admin_ids):
        db.add(
            WalletDepositNotificationOutbox(
                deposit_id=deposit.id,
                recipient_type="admin",
                event_type="admin_manually_approved",
                recipient_telegram_id=telegram_id,
            )
        )

async def enqueue_wallet_deposit_rejected_notification(db, deposit) -> None:
    """Queue a customer rejection notice in the caller's transaction."""
    customer = await db.get(Customer, deposit.customer_id)
    if customer is None or customer.telegram_id is None:
        return

    db.add(
        WalletDepositNotificationOutbox(
            deposit_id=deposit.id,
            recipient_type="customer",
            event_type="customer_rejected",
            recipient_telegram_id=customer.telegram_id,
        )
    )
