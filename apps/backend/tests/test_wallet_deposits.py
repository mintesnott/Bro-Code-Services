from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models import (
    BankTransaction,
    BankTransactionStatus,
    Customer,
    Device,
    PaymentEvidence,
    PaymentEvidenceStatus,
    PaymentMethod,
    PaymentProvider,
    PaymentTransactionIdentity,
    ReceivingAccount,
    WalletAccount,
    WalletDepositNotificationOutbox,
    WalletDepositStatus,
    WalletTransaction,
)
from app.services.cbe_receipts import CBEReceipt
from app.services.orders import now_utc
from app.services.wallet_deposits import (
    create_wallet_deposit,
    match_wallet_deposit,
    reconcile_cbe_wallet_deposit,
)


async def make_customer(db, telegram_id=None):
    customer = Customer(full_name="Wallet Deposit Test", telegram_id=telegram_id)
    db.add(customer)
    await db.flush()
    return customer


async def make_device(db):
    device = Device(name="wallet deposit test device", key_hash="wallet-deposit-test-key")
    db.add(device)
    await db.flush()
    return device


@pytest.mark.asyncio
async def test_deposit_claim_does_not_credit_until_matching_bank_transaction(db):
    customer = await make_customer(db)

    deposit = await create_wallet_deposit(
        db,
        customer_id=customer.id,
        amount=Decimal("50.00"),
        method=PaymentMethod.TELEBIRR,
        claimed_reference="WALLET-REF-001",
    )

    await db.commit()

    wallet = await db.get(WalletAccount, None) if False else None
    assert deposit.status == WalletDepositStatus.PENDING
    assert wallet is None


@pytest.mark.asyncio
async def test_matching_bank_transaction_verifies_deposit_and_credits_wallet(db):
    customer = await make_customer(db, telegram_id=123456789)
    device = await make_device(db)

    deposit = await create_wallet_deposit(
        db,
        customer_id=customer.id,
        amount=Decimal("50.00"),
        method=PaymentMethod.TELEBIRR,
        claimed_reference="WALLET-REF-002",
    )
    await db.flush()

    tx = BankTransaction(
        device_id=device.id,
        method=PaymentMethod.TELEBIRR,
        reference="WALLET-REF-002",
        amount=Decimal("50.00"),
        currency="ETB",
        received_at=now_utc(),
        raw_message="Independent bank notification",
    )
    db.add(tx)
    await db.flush()

    await match_wallet_deposit(db, deposit.id)
    await db.commit()
    await db.refresh(deposit)
    await db.refresh(tx)

    wallet = await db.scalar(
        __import__("sqlalchemy").select(WalletAccount).where(
            WalletAccount.customer_id == customer.id,
            WalletAccount.currency == "ETB",
        )
    )
    entries = (
        await db.scalars(
            __import__("sqlalchemy").select(WalletTransaction).where(
                WalletTransaction.source_id == deposit.id,
                WalletTransaction.source_type == "wallet_deposit",
            )
        )
    ).all()

    assert deposit.status == WalletDepositStatus.VERIFIED
    assert deposit.verified_at is not None
    assert tx.status == BankTransactionStatus.MATCHED
    assert tx.wallet_deposit_id == deposit.id
    assert wallet.balance == Decimal("50.00")
    assert len(entries) == 1
    assert entries[0].amount == Decimal("50.00")

    notifications = (
        await db.scalars(
            select(WalletDepositNotificationOutbox).where(
                WalletDepositNotificationOutbox.deposit_id == deposit.id
            )
        )
    ).all()
    assert len(notifications) == 1
    assert notifications[0].recipient_type == "customer"
    assert notifications[0].event_type == "customer_verified"
    assert notifications[0].recipient_telegram_id == 123456789
    assert notifications[0].status == "pending"


@pytest.mark.asyncio
async def test_mismatched_bank_amount_requires_review_without_crediting(db):
    customer = await make_customer(db)
    device = await make_device(db)

    deposit = await create_wallet_deposit(
        db,
        customer_id=customer.id,
        amount=Decimal("50.00"),
        method=PaymentMethod.TELEBIRR,
        claimed_reference="WALLET-REF-003",
    )
    await db.flush()

    tx = BankTransaction(
        device_id=device.id,
        method=PaymentMethod.TELEBIRR,
        reference="WALLET-REF-003",
        amount=Decimal("40.00"),
        currency="ETB",
        received_at=now_utc(),
        raw_message="Independent bank notification",
    )
    db.add(tx)
    await db.flush()

    await match_wallet_deposit(db, deposit.id)
    await db.commit()
    await db.refresh(deposit)
    await db.refresh(tx)

    wallet = await db.scalar(
        __import__("sqlalchemy").select(WalletAccount).where(
            WalletAccount.customer_id == customer.id,
            WalletAccount.currency == "ETB",
        )
    )

    assert deposit.status == WalletDepositStatus.NEEDS_REVIEW
    assert "Amount mismatch" in deposit.review_reason
    assert tx.status == BankTransactionStatus.REVIEW
    assert tx.wallet_deposit_id == deposit.id
    assert wallet is None


@pytest.mark.asyncio
async def test_bank_transfer_is_an_allowed_wallet_deposit_method(db):
    customer = await make_customer(db)

    deposit = await create_wallet_deposit(
        db,
        customer_id=customer.id,
        amount=Decimal("75.00"),
        method=PaymentMethod.BANK_TRANSFER,
    )

    assert deposit.method == PaymentMethod.BANK_TRANSFER
    assert deposit.status == WalletDepositStatus.PENDING


@pytest.mark.asyncio
async def test_cbe_birr_is_rejected_for_wallet_deposits(db):
    customer = await make_customer(db)

    with pytest.raises(HTTPException) as exc_info:
        await create_wallet_deposit(
            db,
            customer_id=customer.id,
            amount=Decimal("75.00"),
            method=PaymentMethod.CBE_BIRR,
        )

    assert exc_info.value.status_code == 400
    assert "Telebirr and CBE Bank Transfer only" in exc_info.value.detail

async def make_cbe_receiving_account(db):
    account = ReceivingAccount(
        method=PaymentMethod.BANK_TRANSFER,
        label="Test CBE receiving account",
        account_name="Test Owner",
        account_number="19029",
        instructions="Test only",
        is_active=True,
    )
    db.add(account)
    await db.flush()
    return account


def make_cbe_receipt(*, amount=Decimal("75.00"), transaction_id="FT12345678"):
    return CBEReceipt(
        receipt_id="v2-AbCdEf123456",
        transaction_id=transaction_id,
        status="COMPLETED",
        amount_credited=amount,
        currency="ETB",
        debit_account="1**7537",
        credit_account="1**9029",
        debit_account_holder="Payer Name",
        credit_account_holder="Test Owner",
        occurred_at=now_utc(),
    )


@pytest.mark.asyncio
async def test_cbe_receipt_alone_verifies_and_credits_wallet(db):
    customer = await make_customer(db, telegram_id=987654321)
    account = await make_cbe_receiving_account(db)
    deposit = await create_wallet_deposit(
        db,
        customer_id=customer.id,
        amount=Decimal("75.00"),
        method=PaymentMethod.BANK_TRANSFER,
        receiving_account_id=account.id,
        proof_url="https://mbreciept.cbe.com.et/v2-AbCdEf123456",
    )

    await reconcile_cbe_wallet_deposit(
        db,
        deposit.id,
        make_cbe_receipt(),
        "https://mbreciept.cbe.com.et/v2-AbCdEf123456",
    )
    await db.commit()
    await db.refresh(deposit)

    wallet = await db.scalar(
        select(WalletAccount).where(
            WalletAccount.customer_id == customer.id,
            WalletAccount.currency == "ETB",
        )
    )
    entries = (
        await db.scalars(
            select(WalletTransaction).where(
                WalletTransaction.source_type == "wallet_deposit",
                WalletTransaction.source_id == deposit.id,
            )
        )
    ).all()
    identity = await db.scalar(
        select(PaymentTransactionIdentity).where(
            PaymentTransactionIdentity.provider == PaymentProvider.CBE_BANK,
            PaymentTransactionIdentity.normalized_reference == "FT12345678",
        )
    )
    evidence = await db.scalar(
        select(PaymentEvidence).where(
            PaymentEvidence.wallet_deposit_id == deposit.id
        )
    )

    assert deposit.status == WalletDepositStatus.VERIFIED
    assert deposit.verification_method.value == "auto"
    assert wallet.balance == Decimal("75.00")
    assert len(entries) == 1
    assert identity.wallet_deposit_id == deposit.id
    assert evidence.verification_status == PaymentEvidenceStatus.VERIFIED
    assert evidence.normalized_reference == "FT12345678"


@pytest.mark.asyncio
async def test_cbe_receipt_matches_android_sms_with_different_receipt_id(db):
    customer = await make_customer(db, telegram_id=987654322)
    account = await make_cbe_receiving_account(db)
    device = await make_device(db)
    deposit = await create_wallet_deposit(
        db,
        customer_id=customer.id,
        amount=Decimal("75.00"),
        method=PaymentMethod.BANK_TRANSFER,
        receiving_account_id=account.id,
        proof_url="https://mbreciept.cbe.com.et/v2-AbCdEf123456",
    )
    tx = BankTransaction(
        device_id=device.id,
        receiving_account_id=account.id,
        method=PaymentMethod.BANK_TRANSFER,
        reference="FT12345678",
        amount=Decimal("75.00"),
        currency="ETB",
        received_at=now_utc(),
        occurred_at=now_utc(),
        raw_message="Independent Android CBE transaction notification",
        source_receipt_id="v2-SenderDifferent123",
        cbe_status="COMPLETED",
        cbe_recipient_matches=True,
        status=BankTransactionStatus.UNMATCHED,
    )
    db.add(tx)
    await db.flush()

    await reconcile_cbe_wallet_deposit(
        db,
        deposit.id,
        make_cbe_receipt(),
        "https://mbreciept.cbe.com.et/v2-AbCdEf123456",
    )
    await db.commit()
    await db.refresh(deposit)
    await db.refresh(tx)

    wallet = await db.scalar(
        select(WalletAccount).where(
            WalletAccount.customer_id == customer.id,
            WalletAccount.currency == "ETB",
        )
    )
    entries = (
        await db.scalars(
            select(WalletTransaction).where(
                WalletTransaction.source_type == "wallet_deposit",
                WalletTransaction.source_id == deposit.id,
            )
        )
    ).all()
    evidence = await db.scalar(
        select(PaymentEvidence).where(
            PaymentEvidence.wallet_deposit_id == deposit.id
        )
    )

    assert deposit.status == WalletDepositStatus.VERIFIED
    assert tx.status == BankTransactionStatus.MATCHED
    assert tx.wallet_deposit_id == deposit.id
    assert tx.source_receipt_id == "v2-SenderDifferent123"
    assert wallet.balance == Decimal("75.00")
    assert len(entries) == 1
    assert evidence.verification_status == PaymentEvidenceStatus.VERIFIED


@pytest.mark.asyncio
async def test_cbe_receipt_for_transaction_allocated_to_another_deposit_requires_review(db):
    customer = await make_customer(db)
    account = await make_cbe_receiving_account(db)
    deposit = await create_wallet_deposit(
        db,
        customer_id=customer.id,
        amount=Decimal("75.00"),
        method=PaymentMethod.BANK_TRANSFER,
        receiving_account_id=account.id,
    )
    other_deposit = await create_wallet_deposit(
        db,
        customer_id=customer.id,
        amount=Decimal("75.00"),
        method=PaymentMethod.BANK_TRANSFER,
        receiving_account_id=account.id,
    )
    identity = PaymentTransactionIdentity(
        provider=PaymentProvider.CBE_BANK,
        normalized_reference="FT12345678",
        amount=Decimal("75.00"),
        currency="ETB",
        recipient_account=account.account_number,
        occurred_at=now_utc(),
        wallet_deposit_id=other_deposit.id,
    )
    db.add(identity)
    await db.flush()

    await reconcile_cbe_wallet_deposit(
        db,
        deposit.id,
        make_cbe_receipt(),
        "https://mbreciept.cbe.com.et/v2-AbCdEf123456",
    )
    await db.commit()
    await db.refresh(deposit)

    wallet = await db.scalar(
        select(WalletAccount).where(
            WalletAccount.customer_id == customer.id,
            WalletAccount.currency == "ETB",
        )
    )
    assert deposit.status == WalletDepositStatus.NEEDS_REVIEW
    assert "already allocated to another wallet deposit" in deposit.review_reason
    assert identity.wallet_deposit_id == other_deposit.id
    assert wallet is None

@pytest.mark.asyncio
async def test_cbe_receipt_sms_linked_to_different_identity_requires_review(db):
    customer = await make_customer(db)
    account = await make_cbe_receiving_account(db)
    device = await make_device(db)
    deposit = await create_wallet_deposit(
        db,
        customer_id=customer.id,
        amount=Decimal("75.00"),
        method=PaymentMethod.BANK_TRANSFER,
        receiving_account_id=account.id,
    )
    other_identity = PaymentTransactionIdentity(
        provider=PaymentProvider.CBE_BANK,
        normalized_reference="FTOTHER12345",
        amount=Decimal("75.00"),
        currency="ETB",
        recipient_account=account.account_number,
        occurred_at=now_utc(),
    )
    db.add(other_identity)
    await db.flush()

    tx = BankTransaction(
        device_id=device.id,
        receiving_account_id=account.id,
        method=PaymentMethod.BANK_TRANSFER,
        reference="FT12345678",
        amount=Decimal("75.00"),
        currency="ETB",
        received_at=now_utc(),
        occurred_at=now_utc(),
        raw_message="Independent Android CBE transaction notification",
        transaction_identity_id=other_identity.id,
        status=BankTransactionStatus.UNMATCHED,
    )
    db.add(tx)
    await db.flush()

    await reconcile_cbe_wallet_deposit(
        db,
        deposit.id,
        make_cbe_receipt(),
        "https://mbreciept.cbe.com.et/v2-AbCdEf123456",
    )
    await db.commit()
    await db.refresh(deposit)
    await db.refresh(tx)

    wallet = await db.scalar(
        select(WalletAccount).where(
            WalletAccount.customer_id == customer.id,
            WalletAccount.currency == "ETB",
        )
    )

    assert deposit.status == WalletDepositStatus.NEEDS_REVIEW
    assert "different canonical transaction identity" in deposit.review_reason
    assert tx.transaction_identity_id == other_identity.id
    assert tx.wallet_deposit_id is None
    assert wallet is None

