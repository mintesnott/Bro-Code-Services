from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models import (
    AdminUser,
    BankTransaction,
    BankTransactionStatus,
    Customer,
    Device,
    PaymentMethod,
    WalletAccount,
    WalletDeposit,
    WalletDepositNotificationOutbox,
    WalletDepositStatus,
    WalletTransaction,
)
from app.services.orders import now_utc
from app.services.wallet_admin import approve_wallet_deposit, reject_wallet_deposit


async def actors(db):
    customer = Customer(full_name="Wallet review customer", telegram_id=123456789)
    admin = AdminUser(
        email="wallet-review@test.local",
        full_name="Wallet reviewer",
        password_hash="not-used",
        role="admin",
    )
    device = Device(name="wallet review device", key_hash="wallet-review-device-key")
    db.add_all([customer, admin, device])
    await db.flush()
    deposit = WalletDeposit(
        customer_id=customer.id,
        amount=Decimal("50.00"),
        currency="ETB",
        method=PaymentMethod.TELEBIRR,
        claimed_reference="WALLET-ADMIN-001",
        status=WalletDepositStatus.NEEDS_REVIEW,
        review_reason="Automatic verification limit",
    )
    db.add(deposit)
    await db.flush()
    return customer, admin, device, deposit


@pytest.mark.asyncio
async def test_admin_approves_deposit_with_matching_independent_evidence(db):
    customer, admin, device, deposit = await actors(db)
    tx = BankTransaction(
        device_id=device.id,
        method=PaymentMethod.TELEBIRR,
        reference="WALLET-ADMIN-001",
        amount=Decimal("50.00"),
        currency="ETB",
        received_at=now_utc(),
        raw_message="Independent payment notification",
        status=BankTransactionStatus.REVIEW,
        wallet_deposit_id=deposit.id,
    )
    db.add(tx)
    await db.commit()

    result = await approve_wallet_deposit(db, deposit.id, admin, tx.id, "Checked receipt", False)
    wallet = await db.scalar(select(WalletAccount).where(WalletAccount.customer_id == customer.id))
    entries = (await db.scalars(select(WalletTransaction).where(
        WalletTransaction.source_type == "wallet_deposit",
        WalletTransaction.source_id == deposit.id,
    ))).all()

    assert result.status == WalletDepositStatus.VERIFIED
    assert result.verification_method.value == "manual"
    assert result.reviewed_by == admin.id
    assert wallet.balance == Decimal("50.00")
    assert len(entries) == 1
    assert tx.status == BankTransactionStatus.MATCHED

    notifications = (
        await db.scalars(
            select(WalletDepositNotificationOutbox).where(
                WalletDepositNotificationOutbox.deposit_id == deposit.id
            )
        )
    ).all()
    assert len(notifications) == 4
    customer_notifications = [
        item for item in notifications if item.recipient_type == "customer"
    ]
    admin_notifications = [
        item for item in notifications if item.recipient_type == "admin"
    ]
    assert len(customer_notifications) == 1
    assert customer_notifications[0].event_type == "customer_verified"
    assert customer_notifications[0].recipient_telegram_id == 123456789
    assert len(admin_notifications) == 3
    assert {item.recipient_telegram_id for item in admin_notifications} == {
        9001, 9002, 9003
    }
    assert all(item.event_type == "admin_manually_approved" for item in admin_notifications)
    assert all(item.status == "pending" for item in notifications)


@pytest.mark.asyncio
async def test_manual_approval_without_evidence_requires_super_admin_override(db):
    customer, admin, _, deposit = await actors(db)

    with pytest.raises(HTTPException) as exc:
        await approve_wallet_deposit(db, deposit.id, admin, None, "Checked manually", False)
    assert exc.value.status_code == 403

    admin.role = "super_admin"
    result = await approve_wallet_deposit(db, deposit.id, admin, None, "Verified outside system", True)
    wallet = await db.scalar(select(WalletAccount).where(WalletAccount.customer_id == customer.id))
    assert result.verification_method.value == "override"
    assert wallet.balance == Decimal("50.00")


@pytest.mark.asyncio
async def test_mismatched_amount_requires_super_admin_override_and_audit_note(db):
    customer, admin, device, deposit = await actors(db)
    tx = BankTransaction(
        device_id=device.id,
        method=PaymentMethod.TELEBIRR,
        reference="WALLET-ADMIN-001",
        amount=Decimal("40.00"),
        currency="ETB",
        received_at=now_utc(),
        raw_message="Independent notification",
        status=BankTransactionStatus.REVIEW,
        wallet_deposit_id=deposit.id,
    )
    db.add(tx)
    await db.commit()

    with pytest.raises(HTTPException) as exc:
        await approve_wallet_deposit(db, deposit.id, admin, tx.id, "Mismatch", False)
    assert exc.value.status_code == 403

    admin.role = "super_admin"
    with pytest.raises(HTTPException) as exc:
        await approve_wallet_deposit(db, deposit.id, admin, tx.id, "no", True)
    assert exc.value.status_code == 400

    result = await approve_wallet_deposit(db, deposit.id, admin, tx.id, "Confirmed external receipt", True)
    wallet = await db.scalar(select(WalletAccount).where(WalletAccount.customer_id == customer.id))
    assert result.verification_method.value == "override"
    assert wallet.balance == Decimal("50.00")


@pytest.mark.asyncio
async def test_rejection_releases_candidate_transaction_without_crediting(db):
    customer, admin, device, deposit = await actors(db)
    tx = BankTransaction(
        device_id=device.id,
        method=PaymentMethod.TELEBIRR,
        reference="WALLET-ADMIN-001",
        amount=Decimal("40.00"),
        currency="ETB",
        received_at=now_utc(),
        raw_message="Independent notification",
        status=BankTransactionStatus.REVIEW,
        wallet_deposit_id=deposit.id,
    )
    db.add(tx)
    await db.commit()

    result = await reject_wallet_deposit(db, deposit.id, admin, "Could not verify receipt")
    wallet = await db.scalar(select(WalletAccount).where(WalletAccount.customer_id == customer.id))
    await db.refresh(tx)

    assert result.status == WalletDepositStatus.REJECTED
    assert result.reviewed_by == admin.id
    assert tx.wallet_deposit_id is None
    assert tx.status == BankTransactionStatus.UNMATCHED
    assert wallet is None

    notifications = (
        await db.scalars(
            select(WalletDepositNotificationOutbox).where(
                WalletDepositNotificationOutbox.deposit_id == deposit.id
            )
        )
    ).all()
    assert len(notifications) == 1
    assert notifications[0].recipient_type == "customer"
    assert notifications[0].event_type == "customer_rejected"
    assert notifications[0].recipient_telegram_id == customer.telegram_id
    assert notifications[0].status == "pending"


@pytest.mark.asyncio
async def test_verified_deposit_cannot_be_approved_twice(db):
    customer, admin, _, deposit = await actors(db)
    admin.role = "super_admin"
    await approve_wallet_deposit(db, deposit.id, admin, None, "Verified externally", True)

    with pytest.raises(HTTPException) as exc:
        await approve_wallet_deposit(db, deposit.id, admin, None, "Again", True)
    assert exc.value.status_code == 409

    wallet = await db.scalar(select(WalletAccount).where(WalletAccount.customer_id == customer.id))
    entries = (await db.scalars(select(WalletTransaction).where(
        WalletTransaction.source_id == deposit.id,
        WalletTransaction.source_type == "wallet_deposit",
    ))).all()
    assert wallet.balance == Decimal("50.00")
    assert len(entries) == 1


async def test_admin_api_lists_wallet_deposits_with_customer_details(client, db, admin_h):
    from tests.helpers import API

    customer = Customer(
        full_name="API Wallet Customer",
        telegram_id=987654321,
    )
    db.add(customer)
    await db.flush()
    deposit = WalletDeposit(
        customer_id=customer.id,
        amount=Decimal("75.00"),
        currency="ETB",
        method=PaymentMethod.TELEBIRR,
        claimed_reference="API-WALLET-001",
        status=WalletDepositStatus.NEEDS_REVIEW,
    )
    db.add(deposit)
    await db.commit()

    response = await client.get(
        f"{API}/admin/wallet-deposits",
        headers=admin_h,
    )

    assert response.status_code == 200, response.text
    result = next(item for item in response.json() if item["id"] == str(deposit.id))
    assert result["customer_id"] == str(customer.id)
    assert result["customer_full_name"] == "API Wallet Customer"
    assert result["customer_telegram_id"] == 987654321
    assert result["amount"] == "75.00"


async def test_admin_api_rejects_wallet_deposit_without_credit(client, db, admin_h):
    from tests.helpers import API

    customer = Customer(full_name="API Rejection Customer")
    db.add(customer)
    await db.flush()
    deposit = WalletDeposit(
        customer_id=customer.id,
        amount=Decimal("35.00"),
        currency="ETB",
        method=PaymentMethod.TELEBIRR,
        status=WalletDepositStatus.PENDING,
    )
    db.add(deposit)
    await db.commit()

    response = await client.post(
        f"{API}/admin/wallet-deposits/{deposit.id}/reject",
        json={"reason": "Could not verify the deposit"},
        headers=admin_h,
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "rejected"
    assert response.json()["customer_full_name"] == "API Rejection Customer"

    wallet = await db.scalar(
        select(WalletAccount).where(WalletAccount.customer_id == customer.id)
    )
    assert wallet is None


async def test_super_admin_api_approves_wallet_deposit_with_override(client, db, super_h):
    from tests.helpers import API

    customer = Customer(full_name="API Approval Customer")
    db.add(customer)
    await db.flush()
    deposit = WalletDeposit(
        customer_id=customer.id,
        amount=Decimal("60.00"),
        currency="ETB",
        method=PaymentMethod.TELEBIRR,
        status=WalletDepositStatus.NEEDS_REVIEW,
    )
    db.add(deposit)
    await db.commit()

    response = await client.post(
        f"{API}/admin/wallet-deposits/{deposit.id}/approve",
        json={"note": "Verified against the external receipt"},
        headers=super_h,
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "verified"
    assert result["verification_method"] == "override"
    assert result["customer_full_name"] == "API Approval Customer"

    wallet = await db.scalar(
        select(WalletAccount).where(WalletAccount.customer_id == customer.id)
    )
    assert wallet is not None
    assert wallet.balance == Decimal("60.00")
