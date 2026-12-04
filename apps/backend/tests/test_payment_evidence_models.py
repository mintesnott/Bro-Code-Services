from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import Customer, Order
from app.models.payment import Payment, PaymentMethod
from app.models.payment_evidence import (
    PaymentEvidence,
    PaymentEvidenceSource,
    PaymentEvidenceStatus,
    PaymentProvider,
    PaymentTransactionIdentity,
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
