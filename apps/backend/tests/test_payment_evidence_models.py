from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import Customer, Device, Order
from app.models.banking import BankTransaction
from app.models.payment import Payment, PaymentMethod
from app.models.payment_evidence import (
    PaymentEvidence,
    PaymentEvidenceSource,
    PaymentEvidenceStatus,
    PaymentProvider,
    PaymentTransactionIdentity,
    PaymentTransactionReference,
    PaymentTransactionReferenceSource,
)
from app.models.wallet import WalletDeposit
from tests.helpers import claim, place_order, register_customer


async def create_funding_targets(client, bot_h, catalog, db):
    await register_customer(client, bot_h)

    order_data = await place_order(client, bot_h, catalog.p5.id)
    response = await claim(
        client,
        bot_h,
        order_data["order_number"],
        "EVIDENCE-TEST-001",
    )
    assert response.status_code == 201, response.text

    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )
    payment = await db.scalar(
        select(Payment).where(Payment.order_id == order.id)
    )
    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 1001)
    )

    deposit = WalletDeposit(
        customer_id=customer.id,
        amount=Decimal("100.00"),
        currency="ETB",
        method=PaymentMethod.TELEBIRR,
    )
    db.add(deposit)
    await db.flush()

    return payment, deposit


async def assert_integrity_error(db, record):
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            db.add(record)
            await db.flush()


async def test_transaction_identity_provider_reference_is_unique(
    client, bot_h, catalog, db
):
    payment, _ = await create_funding_targets(client, bot_h, catalog, db)

    identity = PaymentTransactionIdentity(
        provider=PaymentProvider.CBE_BANK,
        normalized_reference="CBE-UNIQUE-001",
        amount=Decimal("100.00"),
        currency="ETB",
        payment_id=payment.id,
    )
    db.add(identity)
    await db.flush()

    duplicate = PaymentTransactionIdentity(
        provider=PaymentProvider.CBE_BANK,
        normalized_reference="CBE-UNIQUE-001",
        amount=Decimal("100.00"),
        currency="ETB",
    )
    await assert_integrity_error(db, duplicate)


async def test_transaction_identity_cannot_target_payment_and_deposit(
    client, bot_h, catalog, db
):
    payment, deposit = await create_funding_targets(client, bot_h, catalog, db)

    identity = PaymentTransactionIdentity(
        provider=PaymentProvider.TELEBIRR,
        normalized_reference="CROSS-TARGET-001",
        amount=Decimal("100.00"),
        currency="ETB",
        payment_id=payment.id,
        wallet_deposit_id=deposit.id,
    )
    await assert_integrity_error(db, identity)


async def test_payment_evidence_requires_exactly_one_target(
    client, bot_h, catalog, db
):
    payment, deposit = await create_funding_targets(client, bot_h, catalog, db)

    no_target = PaymentEvidence(
        provider=PaymentProvider.TELEBIRR,
        submitted_url="https://example.com/receipt/1",
    )
    await assert_integrity_error(db, no_target)

    both_targets = PaymentEvidence(
        payment_id=payment.id,
        wallet_deposit_id=deposit.id,
        provider=PaymentProvider.TELEBIRR,
        submitted_url="https://example.com/receipt/2",
    )
    await assert_integrity_error(db, both_targets)


async def test_payment_current_customer_link_is_unique_but_history_is_retained(
    client, bot_h, catalog, db
):
    payment, _ = await create_funding_targets(client, bot_h, catalog, db)

    first = PaymentEvidence(
        payment_id=payment.id,
        provider=PaymentProvider.TELEBIRR,
        source=PaymentEvidenceSource.CUSTOMER_LINK,
        submitted_url="https://example.com/receipt/first",
        verification_status=PaymentEvidenceStatus.PENDING,
        is_current=True,
    )
    db.add(first)
    await db.flush()

    duplicate_current = PaymentEvidence(
        payment_id=payment.id,
        provider=PaymentProvider.TELEBIRR,
        source=PaymentEvidenceSource.CUSTOMER_LINK,
        submitted_url="https://example.com/receipt/second",
        is_current=True,
    )
    await assert_integrity_error(db, duplicate_current)

    first.is_current = False
    await db.flush()

    replacement = PaymentEvidence(
        payment_id=payment.id,
        provider=PaymentProvider.TELEBIRR,
        source=PaymentEvidenceSource.CUSTOMER_LINK,
        submitted_url="https://example.com/receipt/second",
        is_current=True,
    )
    db.add(replacement)
    await db.flush()

    assert first.is_current is False
    assert replacement.is_current is True


async def test_wallet_deposit_current_customer_link_is_unique(
    client, bot_h, catalog, db
):
    _, deposit = await create_funding_targets(client, bot_h, catalog, db)

    first = PaymentEvidence(
        wallet_deposit_id=deposit.id,
        provider=PaymentProvider.CBE_BANK,
        source=PaymentEvidenceSource.CUSTOMER_LINK,
        submitted_url="https://example.com/receipt/deposit-first",
        is_current=True,
    )
    db.add(first)
    await db.flush()

    duplicate = PaymentEvidence(
        wallet_deposit_id=deposit.id,
        provider=PaymentProvider.CBE_BANK,
        source=PaymentEvidenceSource.CUSTOMER_LINK,
        submitted_url="https://example.com/receipt/deposit-second",
        is_current=True,
    )
    await assert_integrity_error(db, duplicate)


async def test_manual_evidence_does_not_use_customer_link_uniqueness_limit(
    client, bot_h, catalog, db
):
    payment, _ = await create_funding_targets(client, bot_h, catalog, db)

    first = PaymentEvidence(
        payment_id=payment.id,
        provider=PaymentProvider.TELEBIRR,
        source=PaymentEvidenceSource.MANUAL,
        verification_status=PaymentEvidenceStatus.REVIEW_REQUIRED,
        is_current=True,
    )
    second = PaymentEvidence(
        payment_id=payment.id,
        provider=PaymentProvider.TELEBIRR,
        source=PaymentEvidenceSource.MANUAL,
        verification_status=PaymentEvidenceStatus.REVIEW_REQUIRED,
        is_current=True,
    )

    db.add_all([first, second])
    await db.flush()

    assert first.id is not None
    assert second.id is not None



async def test_transaction_reference_provider_reference_is_unique(
    client, bot_h, catalog, db
):
    payment, _ = await create_funding_targets(client, bot_h, catalog, db)

    first_identity = PaymentTransactionIdentity(
        provider=PaymentProvider.CBE_BANK,
        normalized_reference="REFERENCE-UNIQUE-001",
        amount=Decimal("100.00"),
        payment_id=payment.id,
    )
    second_identity = PaymentTransactionIdentity(
        provider=PaymentProvider.CBE_BIRR,
        normalized_reference="OTHER-REFERENCE-001",
        amount=Decimal("100.00"),
    )
    db.add_all([first_identity, second_identity])
    await db.flush()

    first_reference = PaymentTransactionReference(
        transaction_identity_id=first_identity.id,
        provider=PaymentProvider.CBE_BANK,
        normalized_reference="REFERENCE-UNIQUE-001",
        source=PaymentTransactionReferenceSource.DEVICE_SMS,
    )
    db.add(first_reference)
    await db.flush()

    duplicate = PaymentTransactionReference(
        transaction_identity_id=second_identity.id,
        provider=PaymentProvider.CBE_BANK,
        normalized_reference="REFERENCE-UNIQUE-001",
        source=PaymentTransactionReferenceSource.MANUAL_REVIEW,
    )
    await assert_integrity_error(db, duplicate)


async def test_identity_supports_multiple_provider_references(
    client, bot_h, catalog, db
):
    payment, _ = await create_funding_targets(client, bot_h, catalog, db)

    identity = PaymentTransactionIdentity(
        provider=PaymentProvider.CBE_BANK,
        normalized_reference="CANONICAL-REFERENCE-001",
        amount=Decimal("100.00"),
        payment_id=payment.id,
    )
    db.add(identity)
    await db.flush()

    references = [
        PaymentTransactionReference(
            transaction_identity_id=identity.id,
            provider=PaymentProvider.CBE_BANK,
            normalized_reference="CBE-BANK-ALIAS-001",
            source=PaymentTransactionReferenceSource.DEVICE_SMS,
        ),
        PaymentTransactionReference(
            transaction_identity_id=identity.id,
            provider=PaymentProvider.CBE_BIRR,
            normalized_reference="CBE-BIRR-ALIAS-001",
            source=PaymentTransactionReferenceSource.PROVIDER_RECEIPT,
        ),
    ]
    db.add_all(references)
    await db.flush()

    assert all(reference.id is not None for reference in references)
    assert {reference.source for reference in references} == {
        PaymentTransactionReferenceSource.DEVICE_SMS,
        PaymentTransactionReferenceSource.PROVIDER_RECEIPT,
    }


async def test_multiple_device_sms_records_can_share_transaction_identity(
    client, bot_h, catalog, db, device_h
):
    payment, _ = await create_funding_targets(client, bot_h, catalog, db)

    device_id = await db.scalar(select(Device.id).order_by(Device.created_at.desc()))

    identity = PaymentTransactionIdentity(
        provider=PaymentProvider.CBE_BANK,
        normalized_reference="SHARED-SMS-IDENTITY-001",
        amount=Decimal("100.00"),
        payment_id=payment.id,
    )
    db.add(identity)
    await db.flush()

    received_at = datetime.now(UTC)
    transactions = [
        BankTransaction(
            device_id=device_id,
            method=PaymentMethod.BANK_TRANSFER,
            reference="SHARED-SMS-BANK-001",
            amount=Decimal("100.00"),
            currency="ETB",
            received_at=received_at,
            raw_message="Incoming CBE Bank transfer notification",
            transaction_identity_id=identity.id,
        ),
        BankTransaction(
            device_id=device_id,
            method=PaymentMethod.CBE_BIRR,
            reference="SHARED-SMS-BIRR-001",
            amount=Decimal("100.00"),
            currency="ETB",
            received_at=received_at,
            raw_message="Incoming CBE Birr transfer notification",
            transaction_identity_id=identity.id,
        ),
    ]
    db.add_all(transactions)
    await db.flush()

    assert all(transaction.id is not None for transaction in transactions)
    assert {
        transaction.transaction_identity_id for transaction in transactions
    } == {identity.id}
