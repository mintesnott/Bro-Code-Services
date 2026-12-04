import uuid
from datetime import timedelta
from decimal import Decimal

from app.models import (
    Customer,
    WalletAccount,
    WalletTransaction,
    WalletTransactionNotificationOutbox,
)
from app.models.wallet import WalletTransactionType
from app.services.orders import now_utc
from tests.helpers import API


async def _create_notification(db, event_type="wallet_debited"):
    customer = Customer(
        full_name="Wallet Notification Customer",
        telegram_id=82004,
        telegram_username="wallet_test",
    )
    db.add(customer)
    await db.flush()

    account = WalletAccount(
        customer_id=customer.id,
        currency="ETB",
        balance=Decimal("75.00"),
    )
    db.add(account)
    await db.flush()

    transaction = WalletTransaction(
        wallet_account_id=account.id,
        transaction_type=WalletTransactionType.DEBIT,
        amount=Decimal("25.00"),
        balance_after=Decimal("75.00"),
        currency="ETB",
        source_type="order_payment",
        source_id=uuid.uuid4(),
        idempotency_key=f"wallet-notification-test:{uuid.uuid4()}",
    )
    db.add(transaction)
    await db.flush()

    outbox = WalletTransactionNotificationOutbox(
        wallet_transaction_id=transaction.id,
        event_type=event_type,
        recipient_telegram_id=customer.telegram_id,
    )
    db.add(outbox)
    await db.commit()

    return customer, account, transaction, outbox


async def _claim(client, bot_h):
    return await client.post(
        f"{API}/bot/wallet-transaction-notifications/outbox/claim",
        headers=bot_h,
    )


async def test_wallet_transaction_notification_claim_returns_ledger_snapshot(
    client, db, bot_h
):
    customer, _account, transaction, outbox = await _create_notification(db)

    response = await _claim(client, bot_h)

    assert response.status_code == 200, response.text
    [item] = response.json()

    assert item["outbox_id"] == str(outbox.id)
    assert item["recipient_telegram_id"] == customer.telegram_id
    assert item["event_type"] == "wallet_debited"
    assert item["attempts"] == 1
    assert item["lease_token"]

    assert item["customer"] == {
        "full_name": customer.full_name,
        "telegram_id": customer.telegram_id,
    }
    assert item["transaction"] == {
        "id": str(transaction.id),
        "transaction_type": "debit",
        "amount": "25.00",
        "currency": "ETB",
        "balance_after": "75.00",
    }

    await db.refresh(outbox)
    assert outbox.attempts == 1
    assert outbox.lease_token == uuid.UUID(item["lease_token"])
    assert outbox.locked_until is not None

    second = await _claim(client, bot_h)
    assert second.status_code == 200
    assert second.json() == []


async def test_wallet_transaction_notification_rejects_wrong_lease_token(
    client, db, bot_h
):
    _, _, _, outbox = await _create_notification(db)
    await _claim(client, bot_h)

    ack = await client.post(
        f"{API}/bot/wallet-transaction-notifications/outbox/{outbox.id}/sent",
        headers=bot_h,
        json={"lease_token": str(uuid.uuid4())},
    )

    assert ack.status_code == 409


async def test_wallet_transaction_notification_rejects_expired_lease(
    client, db, bot_h
):
    _, _, _, outbox = await _create_notification(db)
    response = await _claim(client, bot_h)
    [item] = response.json()

    await db.refresh(outbox)
    outbox.locked_until = now_utc() - timedelta(seconds=1)
    await db.commit()

    ack = await client.post(
        f"{API}/bot/wallet-transaction-notifications/outbox/{item['outbox_id']}/sent",
        headers=bot_h,
        json={"lease_token": item["lease_token"]},
    )

    assert ack.status_code == 409


async def test_wallet_transaction_notification_sent_acknowledgement(
    client, db, bot_h
):
    _, _, _, outbox = await _create_notification(db)
    response = await _claim(client, bot_h)
    [item] = response.json()

    ack = await client.post(
        f"{API}/bot/wallet-transaction-notifications/outbox/{item['outbox_id']}/sent",
        headers=bot_h,
        json={"lease_token": item["lease_token"]},
    )

    assert ack.status_code == 200
    assert ack.json() == {"status": "sent"}

    await db.refresh(outbox)
    assert outbox.status == "sent"
    assert outbox.sent_at is not None
    assert outbox.locked_until is None
    assert outbox.lease_token is None
    assert outbox.last_error is None


async def test_wallet_transaction_notification_failure_retries_with_new_lease(
    client, db, bot_h
):
    _, _, _, outbox = await _create_notification(db)
    first_response = await _claim(client, bot_h)
    [first] = first_response.json()

    failure = await client.post(
        f"{API}/bot/wallet-transaction-notifications/outbox/{first['outbox_id']}/failed",
        headers=bot_h,
        json={
            "lease_token": first["lease_token"],
            "error": "Telegram temporarily unavailable",
        },
    )

    assert failure.status_code == 200
    assert failure.json() == {
        "status": "pending",
        "permanent": False,
        "retry_after_seconds": 30,
    }

    await db.refresh(outbox)
    assert outbox.status == "pending"
    assert outbox.attempts == 1
    assert outbox.last_error == "Telegram temporarily unavailable"
    assert outbox.next_attempt_at > now_utc()
    assert outbox.lease_token is None
    assert outbox.locked_until is None

    outbox.next_attempt_at = now_utc() - timedelta(seconds=1)
    await db.commit()

    second_response = await _claim(client, bot_h)
    assert second_response.status_code == 200
    [second] = second_response.json()

    assert second["outbox_id"] == first["outbox_id"]
    assert second["attempts"] == 2
    assert second["lease_token"] != first["lease_token"]


async def test_wallet_transaction_notification_permanent_failure_is_not_retried(
    client, db, bot_h
):
    _, _, _, outbox = await _create_notification(db)
    response = await _claim(client, bot_h)
    [item] = response.json()

    failure = await client.post(
        f"{API}/bot/wallet-transaction-notifications/outbox/{item['outbox_id']}/failed",
        headers=bot_h,
        json={
            "lease_token": item["lease_token"],
            "error": "Recipient blocked the bot",
            "permanent": True,
        },
    )

    assert failure.status_code == 200
    assert failure.json() == {"status": "failed", "permanent": True}

    await db.refresh(outbox)
    assert outbox.status == "failed"
    assert outbox.last_error == "Recipient blocked the bot"
    assert outbox.lease_token is None
    assert outbox.locked_until is None

    retry = await _claim(client, bot_h)
    assert retry.status_code == 200
    assert retry.json() == []


async def test_wallet_transaction_notification_outbox_requires_bot_key(client):
    response = await client.post(
        f"{API}/bot/wallet-transaction-notifications/outbox/claim"
    )
    assert response.status_code == 401
