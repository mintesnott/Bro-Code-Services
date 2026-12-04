import asyncio
import uuid
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.models import Customer
from app.models.wallet import WalletTransactionType
from app.services.wallet import (
    get_or_create_wallet_account,
    post_wallet_transaction,
)


@pytest.fixture
async def wallet_customer(db):
    customer = Customer(full_name="Wallet Test Customer")
    db.add(customer)
    await db.flush()
    return customer


@pytest.mark.asyncio
async def test_get_or_create_wallet_account_is_idempotent(db, wallet_customer):
    first = await get_or_create_wallet_account(db, wallet_customer.id)
    second = await get_or_create_wallet_account(db, wallet_customer.id, "etb")

    assert first.id == second.id
    assert second.balance == Decimal("0.00")
    await db.commit()


@pytest.mark.asyncio
async def test_wallet_credit_updates_balance_and_creates_ledger(db, wallet_customer):
    account = await get_or_create_wallet_account(db, wallet_customer.id)

    entry = await post_wallet_transaction(
        db,
        wallet_account_id=account.id,
        transaction_type=WalletTransactionType.CREDIT,
        amount=Decimal("100.50"),
        idempotency_key="test-credit-001",
        source_type="test",
    )
    await db.commit()

    await db.refresh(account)
    assert account.balance == Decimal("100.50")
    assert entry.balance_after == Decimal("100.50")
    assert entry.amount == Decimal("100.50")


@pytest.mark.asyncio
async def test_wallet_debit_reduces_balance(db, wallet_customer):
    account = await get_or_create_wallet_account(db, wallet_customer.id)
    await post_wallet_transaction(
        db,
        wallet_account_id=account.id,
        transaction_type=WalletTransactionType.CREDIT,
        amount=Decimal("80.00"),
        idempotency_key="test-debit-funding",
        source_type="test",
    )
    debit = await post_wallet_transaction(
        db,
        wallet_account_id=account.id,
        transaction_type=WalletTransactionType.DEBIT,
        amount=Decimal("25.00"),
        idempotency_key="test-debit-001",
        source_type="test",
    )
    await db.commit()

    await db.refresh(account)
    assert account.balance == Decimal("55.00")
    assert debit.balance_after == Decimal("55.00")


@pytest.mark.asyncio
async def test_wallet_rejects_debit_beyond_balance(db, wallet_customer):
    account = await get_or_create_wallet_account(db, wallet_customer.id)

    with pytest.raises(HTTPException) as exc:
        await post_wallet_transaction(
            db,
            wallet_account_id=account.id,
            transaction_type=WalletTransactionType.DEBIT,
            amount=Decimal("1.00"),
            idempotency_key="test-insufficient-001",
            source_type="test",
        )

    assert exc.value.status_code == 409
    await db.rollback()


@pytest.mark.asyncio
async def test_wallet_idempotent_replay_does_not_double_credit(db, wallet_customer):
    account = await get_or_create_wallet_account(db, wallet_customer.id)
    kwargs = {
        "wallet_account_id": account.id,
        "transaction_type": WalletTransactionType.CREDIT,
        "amount": Decimal("12.00"),
        "idempotency_key": "test-replay-001",
        "source_type": "test",
    }

    first = await post_wallet_transaction(db, **kwargs)
    second = await post_wallet_transaction(db, **kwargs)
    await db.commit()
    await db.refresh(account)

    assert first.id == second.id
    assert account.balance == Decimal("12.00")


@pytest.mark.asyncio
async def test_wallet_idempotency_key_cannot_be_reused_for_different_request(db, wallet_customer):
    account = await get_or_create_wallet_account(db, wallet_customer.id)
    await post_wallet_transaction(
        db,
        wallet_account_id=account.id,
        transaction_type=WalletTransactionType.CREDIT,
        amount=Decimal("10.00"),
        idempotency_key="test-conflict-001",
        source_type="test",
    )

    with pytest.raises(HTTPException) as exc:
        await post_wallet_transaction(
            db,
            wallet_account_id=account.id,
            transaction_type=WalletTransactionType.CREDIT,
            amount=Decimal("11.00"),
            idempotency_key="test-conflict-001",
            source_type="test",
        )

    assert exc.value.status_code == 409
    await db.rollback()


@pytest.mark.asyncio
async def test_wallet_rejects_amount_with_more_than_two_decimal_places(db, wallet_customer):
    account = await get_or_create_wallet_account(db, wallet_customer.id)

    with pytest.raises(HTTPException) as exc:
        await post_wallet_transaction(
            db,
            wallet_account_id=account.id,
            transaction_type=WalletTransactionType.CREDIT,
            amount=Decimal("1.001"),
            idempotency_key=f"test-precision-{uuid.uuid4()}",
            source_type="test",
        )

    assert exc.value.status_code == 422
    await db.rollback()


@pytest.mark.asyncio
async def test_wallet_refund_is_a_credit(db, wallet_customer):
    account = await get_or_create_wallet_account(db, wallet_customer.id)
    entry = await post_wallet_transaction(
        db,
        wallet_account_id=account.id,
        transaction_type=WalletTransactionType.REFUND,
        amount=Decimal("7.25"),
        idempotency_key="test-refund-001",
        source_type="test_refund",
    )
    await db.commit()
    await db.refresh(account)

    assert account.balance == Decimal("7.25")
    assert entry.transaction_type == WalletTransactionType.REFUND


@pytest.mark.asyncio
async def test_wallet_concurrent_credits_are_serialized(db, session_factory, wallet_customer):
    account = await get_or_create_wallet_account(db, wallet_customer.id)
    await db.commit()
    account_id = account.id

    async def credit(key):
        async with session_factory() as session:
            await post_wallet_transaction(
                session,
                wallet_account_id=account_id,
                transaction_type=WalletTransactionType.CREDIT,
                amount=Decimal("10.00"),
                idempotency_key=key,
                source_type="concurrency_test",
            )
            await session.commit()

    await asyncio.gather(credit("concurrent-credit-a"), credit("concurrent-credit-b"))

    await db.refresh(account)
    assert account.balance == Decimal("20.00")


@pytest.mark.asyncio
async def test_wallet_concurrent_duplicate_request_credits_once(db, session_factory, wallet_customer):
    account = await get_or_create_wallet_account(db, wallet_customer.id)
    await db.commit()
    account_id = account.id

    async def credit():
        async with session_factory() as session:
            entry = await post_wallet_transaction(
                session,
                wallet_account_id=account_id,
                transaction_type=WalletTransactionType.CREDIT,
                amount=Decimal("15.00"),
                idempotency_key="concurrent-same-credit",
                source_type="concurrency_test",
            )
            await session.commit()
            return entry.id

    first_id, second_id = await asyncio.gather(credit(), credit())

    await db.refresh(account)
    assert first_id == second_id
    assert account.balance == Decimal("15.00")
