from datetime import UTC, datetime
from decimal import Decimal

from app.models import (
    BankTransaction,
    BankTransactionStatus,
    Customer,
    Device,
    PaymentMethod,
    ReceivingAccount,
    WalletAccount,
    WalletDeposit,
    WalletDepositStatus,
)
from tests.helpers import API


async def test_wallet_summary_separates_liability_from_verified_receipts(
    client, db, admin_h
):
    customer_a = Customer(
        full_name="Wallet Customer A",
        telegram_id=81001,
        telegram_username="wallet_a",
        phone="0911008101",
    )
    customer_b = Customer(
        full_name="Wallet Customer B",
        telegram_id=81002,
        telegram_username="wallet_b",
        phone="0911008102",
    )
    customer_c = Customer(
        full_name="Wallet Customer C",
        telegram_id=81003,
        telegram_username="wallet_c",
        phone="0911008103",
    )
    account_a = ReceivingAccount(
        method=PaymentMethod.BANK_TRANSFER,
        label="Account A",
        account_name="Brocode A",
        account_number="10000001",
        is_active=True,
    )
    account_b = ReceivingAccount(
        method=PaymentMethod.BANK_TRANSFER,
        label="Account B",
        account_name="Brocode B",
        account_number="10000002",
        is_active=True,
    )
    device = Device(name="wallet test device", key_hash="a" * 64)

    db.add_all([
        customer_a, customer_b, customer_c, account_a, account_b, device
    ])
    await db.flush()

    db.add_all([
        WalletAccount(
            customer_id=customer_a.id,
            currency="ETB",
            balance=Decimal("70.00"),
        ),
        WalletAccount(
            customer_id=customer_b.id,
            currency="ETB",
            balance=Decimal("0.00"),
        ),
    ])

    deposit_a = WalletDeposit(
        customer_id=customer_a.id,
        amount=Decimal("85000.00"),
        currency="ETB",
        method=PaymentMethod.BANK_TRANSFER,
        status=WalletDepositStatus.VERIFIED,
        receiving_account_id=account_a.id,
    )
    deposit_b = WalletDeposit(
        customer_id=customer_b.id,
        amount=Decimal("40000.00"),
        currency="ETB",
        method=PaymentMethod.BANK_TRANSFER,
        status=WalletDepositStatus.VERIFIED,
        receiving_account_id=account_b.id,
    )
    pending_deposit = WalletDeposit(
        customer_id=customer_c.id,
        amount=Decimal("9000.00"),
        currency="ETB",
        method=PaymentMethod.BANK_TRANSFER,
        status=WalletDepositStatus.PENDING,
        receiving_account_id=account_a.id,
    )
    db.add_all([deposit_a, deposit_b, pending_deposit])
    await db.flush()

    received_at = datetime.now(UTC)
    db.add_all([
        BankTransaction(
            device_id=device.id,
            receiving_account_id=account_a.id,
            method=PaymentMethod.BANK_TRANSFER,
            reference="WALLET-ACCOUNT-A",
            amount=Decimal("85000.00"),
            currency="ETB",
            received_at=received_at,
            raw_message="independent bank SMS A",
            status=BankTransactionStatus.MATCHED,
            wallet_deposit_id=deposit_a.id,
        ),
        BankTransaction(
            device_id=device.id,
            receiving_account_id=account_b.id,
            method=PaymentMethod.BANK_TRANSFER,
            reference="WALLET-ACCOUNT-B",
            amount=Decimal("40000.00"),
            currency="ETB",
            received_at=received_at,
            raw_message="independent bank SMS B",
            status=BankTransactionStatus.MATCHED,
            wallet_deposit_id=deposit_b.id,
        ),
        BankTransaction(
            device_id=device.id,
            receiving_account_id=account_a.id,
            method=PaymentMethod.BANK_TRANSFER,
            reference="WALLET-PENDING",
            amount=Decimal("9000.00"),
            currency="ETB",
            received_at=received_at,
            raw_message="pending deposit SMS",
            status=BankTransactionStatus.MATCHED,
            wallet_deposit_id=pending_deposit.id,
        ),
    ])
    await db.commit()

    response = await client.get(
        f"{API}/admin/wallet-summary", headers=admin_h
    )
    assert response.status_code == 200, response.text
    data = response.json()

    assert Decimal(data["total_customer_liability"]) == Decimal("70.00")
    assert data["customers_with_positive_balance"] == 1
    assert data["total_wallet_customers"] == 2
    assert Decimal(data["total_verified_incoming_funds"]) == Decimal("125000.00")

    accounts = {row["receiving_account_label"]: row for row in data["receiving_accounts"]}
    assert set(accounts) == {"Account A", "Account B"}
    assert Decimal(accounts["Account A"]["verified_amount"]) == Decimal("85000.00")
    assert accounts["Account A"]["transaction_count"] == 1
    assert Decimal(accounts["Account B"]["verified_amount"]) == Decimal("40000.00")
    assert accounts["Account B"]["transaction_count"] == 1


async def test_wallet_customers_search_and_pagination(client, db, admin_h):
    customers = [
        Customer(
            full_name="Wallet Search Alpha",
            telegram_id=82001,
            telegram_username="alpha_wallet",
            phone="0911008201",
        ),
        Customer(
            full_name="Wallet Search Beta",
            telegram_id=82002,
            telegram_username="beta_wallet",
            phone="0911008202",
        ),
    ]
    db.add_all(customers)
    await db.flush()
    db.add_all([
        WalletAccount(
            customer_id=customers[0].id,
            currency="ETB",
            balance=Decimal("100.00"),
        ),
        WalletAccount(
            customer_id=customers[1].id,
            currency="ETB",
            balance=Decimal("50.00"),
        ),
    ])
    await db.commit()

    first_page = await client.get(
        f"{API}/admin/wallet-customers",
        params={"limit": 1, "offset": 0},
        headers=admin_h,
    )
    assert first_page.status_code == 200, first_page.text
    first_data = first_page.json()
    assert first_data["total"] == 2
    assert first_data["limit"] == 1
    assert first_data["offset"] == 0
    assert len(first_data["items"]) == 1
    assert first_data["items"][0]["customer_full_name"] == "Wallet Search Alpha"

    second_page = await client.get(
        f"{API}/admin/wallet-customers",
        params={"limit": 1, "offset": 1},
        headers=admin_h,
    )
    assert second_page.status_code == 200, second_page.text
    assert second_page.json()["items"][0]["customer_full_name"] == "Wallet Search Beta"

    searched = await client.get(
        f"{API}/admin/wallet-customers",
        params={"search": "beta_wallet"},
        headers=admin_h,
    )
    assert searched.status_code == 200, searched.text
    search_data = searched.json()
    assert search_data["total"] == 1
    assert len(search_data["items"]) == 1
    assert search_data["items"][0]["customer_telegram_id"] == 82002
