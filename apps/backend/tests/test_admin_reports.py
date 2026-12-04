from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select, update

from app.models import (
    BankTransaction,
    BankTransactionStatus,
    Customer,
    Device,
    Order,
    Payment,
    PaymentMethod,
    PaymentStatus,
    ReceivingAccount,
    VerificationMethod,
    WalletAccount,
    WalletDeposit,
    WalletDepositStatus,
)
from tests.helpers import API, place_order, register_customer


async def test_report_counts_only_customers_with_orders_in_selected_period(
    client, bot_h, catalog, db, super_h
):
    # Customer 1001 has two orders in the period.
    # Customer 2002 has one order in the period.
    # Customer 3003 has an order outside the period.
    for telegram_id in (1001, 2002, 3003):
        await register_customer(client, bot_h, telegram_id)

    first_order = await place_order(
        client, bot_h, catalog.p5.id, telegram_id=1001
    )
    second_order = await place_order(
        client, bot_h, catalog.p10.id, telegram_id=1001
    )
    third_order = await place_order(
        client, bot_h, catalog.p5.id, telegram_id=2002
    )
    outside_order = await place_order(
        client, bot_h, catalog.p5.id, telegram_id=3003
    )

    inside_period = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
    outside_period = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)

    for order in (first_order, second_order, third_order):
        await db.execute(
            update(Order)
            .where(Order.order_number == order["order_number"])
            .values(created_at=inside_period)
        )

    await db.execute(
        update(Order)
        .where(Order.order_number == outside_order["order_number"])
        .values(created_at=outside_period)
    )

    # New customers is a separate metric based on customer creation dates.
    await db.execute(
        update(Customer)
        .where(Customer.telegram_id == 1001)
        .values(created_at=inside_period)
    )
    await db.execute(
        update(Customer)
        .where(Customer.telegram_id == 2002)
        .values(created_at=outside_period)
    )
    await db.execute(
        update(Customer)
        .where(Customer.telegram_id == 3003)
        .values(created_at=inside_period)
    )
    await db.commit()

    response = await client.get(
        f"{API}/admin/reports",
        params={
            "period": "custom",
            "start_date": "2026-01-10",
            "end_date": "2026-01-20",
        },
        headers=super_h,
    )

    assert response.status_code == 200, response.text
    summary = response.json()["summary"]

    assert summary["orders"] == 3
    assert summary["total_customers"] == 2
    assert summary["new_customers"] == 2


async def test_report_includes_wallet_liability_and_verified_deposits(
    client, bot_h, db, super_h
):
    for telegram_id in (4001, 4002):
        await register_customer(client, bot_h, telegram_id)

    customers = (
        await db.execute(
            select(Customer).where(Customer.telegram_id.in_([4001, 4002]))
        )
    ).scalars().all()
    by_telegram_id = {customer.telegram_id: customer for customer in customers}

    db.add_all([
        WalletAccount(
            customer_id=by_telegram_id[4001].id,
            currency="ETB",
            balance=Decimal("120.50"),
        ),
        WalletAccount(
            customer_id=by_telegram_id[4001].id,
            currency="USD",
            balance=Decimal("5.00"),
        ),
        WalletAccount(
            customer_id=by_telegram_id[4002].id,
            currency="ETB",
            balance=Decimal("0.00"),
        ),
        WalletDeposit(
            customer_id=by_telegram_id[4001].id,
            amount=Decimal("50.00"),
            currency="ETB",
            method=PaymentMethod.TELEBIRR,
            status=WalletDepositStatus.VERIFIED,
            verified_at=datetime(2026, 1, 15, 12, tzinfo=UTC),
        ),
        WalletDeposit(
            customer_id=by_telegram_id[4002].id,
            amount=Decimal("25.00"),
            currency="ETB",
            method=PaymentMethod.BANK_TRANSFER,
            status=WalletDepositStatus.PENDING,
            verified_at=datetime(2026, 1, 15, 12, tzinfo=UTC),
        ),
    ])
    await db.commit()

    response = await client.get(
        f"{API}/admin/reports",
        params={
            "period": "custom",
            "start_date": "2026-01-10",
            "end_date": "2026-01-20",
        },
        headers=super_h,
    )

    assert response.status_code == 200, response.text
    wallet = response.json()["financial"]["wallet"]

    assert wallet["total_wallet_customers"] == 2
    assert wallet["customers_with_positive_balance"] == 1
    assert {
        item["currency"]: item["total_balance"]
        for item in wallet["liability_by_currency"]
    } == {"ETB": "120.50", "USD": "5.00"}
    assert wallet["verified_deposits"]["count"] == 1
    assert wallet["verified_deposits"]["totals_by_currency"] == [
        {"currency": "ETB", "count": 1, "amount": "50.00"}
    ]
    assert wallet["verified_deposits"]["payment_methods"] == [
        {
            "method": "telebirr",
            "currency": "ETB",
            "count": 1,
            "amount": "50.00",
        }
    ]


async def test_wallet_balances_search_pagination_and_permissions(
    client, bot_h, db, super_h, support_h
):
    for telegram_id in (5001, 5002):
        await register_customer(client, bot_h, telegram_id)

    customers = (
        await db.execute(
            select(Customer).where(Customer.telegram_id.in_([5001, 5002]))
        )
    ).scalars().all()
    by_telegram_id = {customer.telegram_id: customer for customer in customers}

    db.add_all([
        WalletAccount(
            customer_id=by_telegram_id[5001].id,
            currency="ETB",
            balance=Decimal("80.00"),
        ),
        WalletAccount(
            customer_id=by_telegram_id[5001].id,
            currency="USD",
            balance=Decimal("3.00"),
        ),
        WalletAccount(
            customer_id=by_telegram_id[5002].id,
            currency="ETB",
            balance=Decimal("0.00"),
        ),
    ])
    await db.commit()

    response = await client.get(
        f"{API}/admin/reports/wallet-balances",
        params={"search": "5001", "limit": 1, "offset": 0},
        headers=super_h,
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["total"] == 2
    assert payload["limit"] == 1
    assert payload["offset"] == 0
    assert len(payload["items"]) == 1
    assert payload["items"][0]["telegram_id"] == 5001

    currency_response = await client.get(
        f"{API}/admin/reports/wallet-balances",
        params={"currency": "usd"},
        headers=super_h,
    )
    assert currency_response.status_code == 200, currency_response.text
    currency_payload = currency_response.json()
    assert currency_payload["total"] == 1
    assert currency_payload["items"][0]["currency"] == "USD"
    assert currency_payload["items"][0]["balance"] == "3.00"

    forbidden = await client.get(
        f"{API}/admin/reports/wallet-balances",
        headers=support_h,
    )
    assert forbidden.status_code == 403


async def test_receiving_account_reconciliation_counts_both_funding_paths_by_currency(
    client, bot_h, catalog, db, super_h
):
    telegram_id = 6001
    await register_customer(client, bot_h, telegram_id)

    order_data = await place_order(
        client, bot_h, catalog.p5.id, telegram_id=telegram_id
    )
    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )
    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == telegram_id)
    )

    received_at = datetime(2026, 1, 15, 12, tzinfo=UTC)
    account = ReceivingAccount(
        method=PaymentMethod.BANK_TRANSFER,
        label="Reconciliation Test Account",
        account_name="Test Account",
        account_number="100000000001",
        is_active=True,
    )
    db.add(account)
    await db.flush()

    device = Device(
        name="Reconciliation Test Device",
        key_hash="reconciliation-test-device-key",
        receiving_account_id=account.id,
        is_active=True,
    )
    db.add(device)
    await db.flush()

    payment = Payment(
        order_id=order.id,
        method=PaymentMethod.BANK_TRANSFER,
        status=PaymentStatus.VERIFIED,
        amount=order.total_amount,
        currency="ETB",
        receiving_account_id=account.id,
        verification_method=VerificationMethod.MANUAL,
        verified_at=received_at,
    )
    deposit = WalletDeposit(
        customer_id=customer.id,
        amount=Decimal("17.25"),
        currency="USD",
        method=PaymentMethod.BANK_TRANSFER,
        status=WalletDepositStatus.VERIFIED,
        receiving_account_id=account.id,
        verification_method=VerificationMethod.MANUAL,
        verified_at=received_at,
    )
    db.add_all([payment, deposit])
    await db.flush()

    order_transaction = BankTransaction(
        device_id=device.id,
        receiving_account_id=account.id,
        method=PaymentMethod.BANK_TRANSFER,
        reference="RECON-ORDER-6001",
        amount=order.total_amount,
        currency="ETB",
        received_at=received_at,
        occurred_at=received_at,
        raw_message="Matched order payment test evidence",
        status=BankTransactionStatus.MATCHED,
        payment_id=payment.id,
        matched_at=received_at,
    )
    deposit_transaction = BankTransaction(
        device_id=device.id,
        receiving_account_id=account.id,
        method=PaymentMethod.BANK_TRANSFER,
        reference="RECON-DEPOSIT-6001",
        amount=Decimal("17.25"),
        currency="USD",
        received_at=received_at,
        occurred_at=received_at,
        raw_message="Matched wallet deposit test evidence",
        status=BankTransactionStatus.MATCHED,
        wallet_deposit_id=deposit.id,
        matched_at=received_at,
    )
    unmatched_transaction = BankTransaction(
        device_id=device.id,
        receiving_account_id=account.id,
        method=PaymentMethod.BANK_TRANSFER,
        reference="RECON-UNMATCHED-6001",
        amount=Decimal("99.00"),
        currency="ETB",
        received_at=received_at,
        occurred_at=received_at,
        raw_message="Unmatched test evidence",
        status=BankTransactionStatus.UNMATCHED,
    )
    db.add_all([
        order_transaction,
        deposit_transaction,
        unmatched_transaction,
    ])
    await db.commit()

    response = await client.get(
        f"{API}/admin/reports",
        params={
            "period": "custom",
            "start_date": "2026-01-10",
            "end_date": "2026-01-20",
        },
        headers=super_h,
    )

    assert response.status_code == 200, response.text
    accounts = response.json()["financial"]["receiving_accounts"]
    result = next(
        item for item in accounts if item["account_id"] == str(account.id)
    )

    assert result["matched_transaction_count"] == 2
    assert result["funding_breakdown"]["order_payments"]
    assert result["funding_breakdown"]["wallet_deposits"]
    assert {
        item["currency"] for item in result["totals_by_currency"]
    } == {"ETB", "USD"}
