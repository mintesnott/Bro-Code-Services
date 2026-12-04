from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.models import (
    Customer,
    Order,
    Payment,
    PaymentMethod,
    PaymentStatus,
    WalletTransactionNotificationOutbox,
)
from app.models.admin_assignment import OrderAssignment
from app.models.banking import BankTransaction
from app.models.wallet import WalletAccount, WalletTransaction, WalletTransactionType
from app.services.wallet import get_or_create_wallet_account, post_wallet_transaction
from tests.helpers import API, claim, ingest, place_order, register_customer


async def _create_funded_order(client, bot_h, db, product_id):
    await register_customer(client, bot_h)
    customer = await db.scalar(select(Customer).where(Customer.telegram_id == 1001))
    account = await get_or_create_wallet_account(db, customer.id, "ETB")

    await post_wallet_transaction(
        db,
        wallet_account_id=account.id,
        transaction_type=WalletTransactionType.CREDIT,
        amount=Decimal("100.00"),
        idempotency_key="test-wallet-funding-1001",
        source_type="test_funding",
    )
    await db.commit()

    order = await place_order(client, bot_h, product_id)
    return account, order


async def _wallet_checkout(client, bot_h, order_number):
    return await client.post(
        f"{API}/bot/orders/{order_number}/wallet-payment",
        params={"telegram_id": 1001},
        headers=bot_h,
    )


@pytest.mark.asyncio
async def test_wallet_checkout_success_settles_order_atomically(client, bot_h, db, catalog):
    account, order_data = await _create_funded_order(
        client, bot_h, db, catalog.p5.id
    )

    response = await _wallet_checkout(client, bot_h, order_data["order_number"])
    assert response.status_code == 200, response.text

    result = response.json()
    assert result["order_status"] == "paid"
    assert result["payment"]["method"] == "wallet"
    assert result["payment"]["status"] == "verified"
    assert Decimal(result["payment"]["amount"]) == Decimal("5.00")

    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )
    payment = await db.scalar(
        select(Payment).where(Payment.order_id == order.id)
    )
    ledger = await db.scalar(
        select(WalletTransaction).where(
            WalletTransaction.idempotency_key == f"order-payment:{order.id}"
        )
    )

    await db.refresh(account)
    await db.refresh(catalog.p5)

    assert payment.method == PaymentMethod.WALLET
    assert payment.status == PaymentStatus.VERIFIED
    assert payment.verification_method is None
    assert payment.verified_at is not None
    assert order.status.value == "paid"

    assert ledger is not None
    assert ledger.transaction_type == WalletTransactionType.DEBIT
    assert ledger.amount == Decimal("5.00")
    assert ledger.source_type == "order_payment"
    assert ledger.source_id == order.id

    debit_notification = await db.scalar(
        select(WalletTransactionNotificationOutbox).where(
            WalletTransactionNotificationOutbox.wallet_transaction_id == ledger.id
        )
    )
    assert debit_notification is not None
    assert debit_notification.event_type == "wallet_debited"
    assert debit_notification.recipient_telegram_id == 1001
    assert debit_notification.status == "pending"

    assert account.balance == Decimal("95.00")
    assert catalog.p5.stock_quantity == 999
    assert catalog.p5.reserved_quantity == 0

    assert await db.scalar(
        select(func.count()).select_from(BankTransaction)
    ) == 0

    assert await db.scalar(
        select(OrderAssignment).where(OrderAssignment.order_id == order.id)
    ) is not None


@pytest.mark.asyncio
async def test_wallet_checkout_rejects_insufficient_balance(client, bot_h, db, catalog):
    await register_customer(client, bot_h)
    order_data = await place_order(client, bot_h, catalog.p5.id)

    response = await _wallet_checkout(client, bot_h, order_data["order_number"])
    assert response.status_code == 409, response.text

    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )

    assert order.status.value == "pending_payment"
    assert await db.scalar(select(Payment).where(Payment.order_id == order.id)) is None
    assert await db.scalar(select(WalletTransaction)) is None
    assert await db.scalar(select(WalletAccount)) is None

    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 1000
    assert catalog.p5.reserved_quantity == 1


@pytest.mark.asyncio
async def test_wallet_checkout_replay_does_not_debit_twice(client, bot_h, db, catalog):
    account, order_data = await _create_funded_order(
        client, bot_h, db, catalog.p5.id
    )

    first = await _wallet_checkout(client, bot_h, order_data["order_number"])
    assert first.status_code == 200, first.text

    second = await _wallet_checkout(client, bot_h, order_data["order_number"])
    assert second.status_code == 200, second.text

    assert second.json()["payment"]["id"] == first.json()["payment"]["id"]

    await db.refresh(account)
    assert account.balance == Decimal("95.00")
    assert await db.scalar(select(func.count()).select_from(Payment)) == 1
    assert await db.scalar(select(func.count()).select_from(WalletTransaction)) == 2


@pytest.mark.asyncio
async def test_existing_bank_claim_blocks_wallet_checkout(client, bot_h, db, catalog):
    account, order_data = await _create_funded_order(
        client, bot_h, db, catalog.p5.id
    )

    bank_claim = await claim(
        client, bot_h, order_data["order_number"], "BANKCLAIMWALLET01"
    )
    assert bank_claim.status_code == 201, bank_claim.text

    response = await _wallet_checkout(client, bot_h, order_data["order_number"])
    assert response.status_code == 409, response.text

    await db.refresh(account)
    assert account.balance == Decimal("100.00")
    assert await db.scalar(select(func.count()).select_from(WalletTransaction)) == 1


@pytest.mark.asyncio
async def test_wallet_paid_order_blocks_bank_claim_and_allows_retry(
    client, bot_h, db, catalog
):
    account, order_data = await _create_funded_order(
        client, bot_h, db, catalog.p5.id
    )

    first = await _wallet_checkout(client, bot_h, order_data["order_number"])
    assert first.status_code == 200, first.text

    bank_claim = await claim(
        client, bot_h, order_data["order_number"], "BANKAFTERWALLET01"
    )
    assert bank_claim.status_code == 409

    retry = await _wallet_checkout(client, bot_h, order_data["order_number"])
    assert retry.status_code == 200, retry.text
    assert retry.json()["payment"]["id"] == first.json()["payment"]["id"]

    await db.refresh(account)
    assert account.balance == Decimal("95.00")
    assert await db.scalar(select(func.count()).select_from(Payment)) == 1


@pytest.mark.asyncio
async def test_expired_order_cannot_be_paid_with_wallet(client, bot_h, db, catalog):
    await register_customer(client, bot_h)
    order_data = await place_order(client, bot_h, catalog.p5.id)

    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )
    order.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await db.commit()

    response = await _wallet_checkout(client, bot_h, order_data["order_number"])
    assert response.status_code == 409, response.text

    await db.refresh(order)
    assert order.status.value == "expired"
    assert await db.scalar(select(Payment)) is None
    assert await db.scalar(select(WalletTransaction)) is None


@pytest.mark.asyncio
async def test_wallet_checkout_rolls_back_if_admin_assignment_fails(
    client, bot_h, db, catalog, monkeypatch
):
    account, order_data = await _create_funded_order(
        client, bot_h, db, catalog.p5.id
    )

    async def fail_assignment(_db, _order):
        raise HTTPException(503, "simulated assignment failure")

    monkeypatch.setattr(
        "app.api.routes.bot.assign_paid_order",
        fail_assignment,
    )

    response = await _wallet_checkout(client, bot_h, order_data["order_number"])
    assert response.status_code == 503, response.text

    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )

    await db.refresh(account)
    await db.refresh(catalog.p5)

    assert order.status.value == "pending_payment"
    assert account.balance == Decimal("100.00")
    assert await db.scalar(select(Payment)) is None

    assert await db.scalar(
        select(WalletTransaction).where(
            WalletTransaction.transaction_type == WalletTransactionType.DEBIT
        )
    ) is None

    assert await db.scalar(select(OrderAssignment)) is None
    assert catalog.p5.stock_quantity == 1000
    assert catalog.p5.reserved_quantity == 1



@pytest.mark.asyncio
async def test_admin_refund_credits_wallet_once(client, bot_h, super_h, db, catalog):
    account, order_data = await _create_funded_order(
        client, bot_h, db, catalog.p5.id
    )

    paid = await _wallet_checkout(client, bot_h, order_data["order_number"])
    assert paid.status_code == 200, paid.text

    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )

    refund_url = f"{API}/admin/orders/{order_data['order_number']}/status"
    response = await client.post(
        refund_url,
        json={"status": "refunded"},
        headers=super_h,
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "refunded"

    await db.refresh(account)
    assert account.balance == Decimal("100.00")

    refund = await db.scalar(
        select(WalletTransaction).where(
            WalletTransaction.idempotency_key == f"order-refund:{order.id}"
        )
    )
    assert refund is not None
    assert refund.transaction_type == WalletTransactionType.REFUND
    assert refund.amount == Decimal("5.00")
    assert refund.source_type == "order_refund"
    assert refund.source_id == order.id
    assert refund.created_by is not None

    refund_notification = await db.scalar(
        select(WalletTransactionNotificationOutbox).where(
            WalletTransactionNotificationOutbox.wallet_transaction_id == refund.id
        )
    )
    assert refund_notification is not None
    assert refund_notification.event_type == "wallet_refunded"
    assert refund_notification.recipient_telegram_id == 1001
    assert refund_notification.status == "pending"

    # A repeated refund request must not credit the wallet again.
    retry = await client.post(
        refund_url,
        json={"status": "refunded"},
        headers=super_h,
    )
    assert retry.status_code == 409

    await db.refresh(account)
    assert account.balance == Decimal("100.00")
    assert await db.scalar(
        select(func.count()).select_from(WalletTransaction).where(
            WalletTransaction.idempotency_key == f"order-refund:{order.id}"
        )
    ) == 1


@pytest.mark.asyncio
async def test_admin_refund_rejects_order_without_verified_payment(
    client, bot_h, super_h, db, catalog
):
    _, order_data = await _create_funded_order(
        client, bot_h, db, catalog.p5.id
    )
    paid = await _wallet_checkout(client, bot_h, order_data["order_number"])
    assert paid.status_code == 200, paid.text

    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )
    payment = await db.scalar(
        select(Payment).where(Payment.order_id == order.id)
    )
    payment.status = PaymentStatus.REJECTED
    await db.commit()

    response = await client.post(
        f"{API}/admin/orders/{order_data['order_number']}/status",
        json={"status": "refunded"},
        headers=super_h,
    )
    assert response.status_code == 409, response.text
    assert "verified payment" in response.text.lower()

    await db.refresh(order)
    assert order.status.value == "paid"
    assert await db.scalar(
        select(WalletTransaction).where(
            WalletTransaction.idempotency_key == f"order-refund:{order.id}"
        )
    ) is None


@pytest.mark.asyncio
async def test_admin_refund_rolls_back_if_wallet_credit_fails(
    client, bot_h, super_h, db, catalog, monkeypatch
):
    account, order_data = await _create_funded_order(
        client, bot_h, db, catalog.p5.id
    )
    paid = await _wallet_checkout(client, bot_h, order_data["order_number"])
    assert paid.status_code == 200, paid.text

    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )

    async def fail_refund(*args, **kwargs):
        raise HTTPException(503, "simulated wallet refund failure")

    monkeypatch.setattr(
        "app.api.routes.admin_orders.post_wallet_transaction",
        fail_refund,
    )

    response = await client.post(
        f"{API}/admin/orders/{order_data['order_number']}/status",
        json={"status": "refunded"},
        headers=super_h,
    )
    assert response.status_code == 503, response.text

    await db.refresh(order)
    await db.refresh(account)

    assert order.status.value == "paid"
    assert account.balance == Decimal("95.00")
    assert await db.scalar(
        select(WalletTransaction).where(
            WalletTransaction.idempotency_key == f"order-refund:{order.id}"
        )
    ) is None
    assert await db.scalar(
        select(func.count())
        .select_from(WalletTransactionNotificationOutbox)
        .join(
            WalletTransaction,
            WalletTransaction.id
            == WalletTransactionNotificationOutbox.wallet_transaction_id,
        )
        .where(
            WalletTransaction.idempotency_key == f"order-refund:{order.id}"
        )
    ) == 0


@pytest.mark.asyncio
async def test_admin_refund_of_verified_bank_payment_credits_wallet(
    client, bot_h, device_h, super_h, db, catalog
):
    await register_customer(client, bot_h)
    order_data = await place_order(client, bot_h, catalog.p5.id)

    claimed = await claim(
        client, bot_h, order_data["order_number"], "BANKREFUND01"
    )
    assert claimed.status_code == 201
    assert claimed.json()["payment"]["status"] == "pending"

    matched = await ingest(client, device_h, "BANKREFUND01", "5.00")
    assert matched.status_code == 200, matched.text
    assert matched.json()["status"] == "matched"

    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )
    payment = await db.scalar(
        select(Payment).where(Payment.order_id == order.id)
    )
    assert payment.method != PaymentMethod.WALLET
    assert payment.status == PaymentStatus.VERIFIED
    assert order.status.value == "paid"

    response = await client.post(
        f"{API}/admin/orders/{order_data['order_number']}/status",
        json={"status": "refunded"},
        headers=super_h,
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "refunded"

    account = await get_or_create_wallet_account(
        db, order.customer_id, order.currency
    )
    await db.refresh(account)
    assert account.balance == Decimal("5.00")

    refund = await db.scalar(
        select(WalletTransaction).where(
            WalletTransaction.idempotency_key == f"order-refund:{order.id}"
        )
    )
    assert refund is not None
    assert refund.transaction_type == WalletTransactionType.REFUND
    assert refund.amount == order.total_amount
    assert refund.source_type == "order_refund"
    assert refund.source_id == order.id
