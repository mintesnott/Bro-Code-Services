from datetime import UTC, datetime, timedelta
from decimal import Decimal
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.models import AdminUser, Customer
from app.models.order import Order, OrderStatus
from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardCampaignEventOutbox,
    RewardClaim,
    RewardClaimStatus,
    RewardDelivery,
    RewardDeliveryOutbox,
    RewardTransaction,
    RewardType,
)
from app.models.wallet import WalletAccount, WalletTransaction
from app.services.reward_allocation import allocate_automatic_reward
from app.services.reward_claims import confirm_reward_delivery


async def _setup_case(
    db,
    *,
    reward_type=RewardType.STORE_CREDIT,
    budget=Decimal("100.00"),
    reward_cost=Decimal("10.00"),
    reward_value=Decimal("25.00"),
    max_winners=5,
    catalog=None,
):
    suffix = uuid.uuid4().hex[:10]
    admin = AdminUser(
        email=f"allocation-{suffix}@test.local",
        full_name="Allocation Admin",
        password_hash="test-hash",
        role="super_admin",
    )
    customer = Customer(full_name="Allocation Customer")

    now = datetime.now(UTC)
    campaign = RewardCampaign(
        name=f"Milestone {suffix}",
        campaign_type=CampaignType.MILESTONE,
        reward_type=reward_type,
        reward_value=reward_value,
        reward_cost=reward_cost,
        currency="ETB",
        minimum_paid_orders=2,
        max_winners=max_winners,
        budget_limit=budget,
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=2),
        ends_at=now + timedelta(days=2),
        is_active=True,
        created_by=admin.id,
    )

    if reward_type in (RewardType.FREE_ADDON, RewardType.PHYSICAL_GIFT):
        assert catalog is not None
        campaign.reward_product_id = catalog.p5.id

    db.add_all([admin, customer, campaign])
    await db.flush()

    order = Order(
        order_number=f"AL{suffix}",
        customer_id=customer.id,
        status=OrderStatus.COMPLETED,
        completed_at=now - timedelta(hours=1),
        subtotal_amount=Decimal("10.00"),
        discount_amount=Decimal("0.00"),
        total_amount=Decimal("10.00"),
        expires_at=now + timedelta(days=1),
        currency="ETB",
    )
    db.add(order)
    await db.flush()

    return {
        "admin": admin,
        "customer": customer,
        "campaign": campaign,
        "order": order,
        "now": now,
    }


@pytest.mark.asyncio
async def test_store_credit_allocation_is_fulfilled_and_exhausts_campaign(db):
    case = await _setup_case(db, max_winners=1)

    claim = await allocate_automatic_reward(
        db,
        campaign_id=case["campaign"].id,
        customer_id=case["customer"].id,
        order_id=case["order"].id,
    )

    await db.refresh(case["campaign"])
    wallet = await db.scalar(
        select(WalletAccount).where(
            WalletAccount.customer_id == case["customer"].id,
            WalletAccount.currency == "ETB",
        )
    )
    wallet_transactions = list(
        (
            await db.scalars(
                select(WalletTransaction).where(
                    WalletTransaction.source_id == claim.id
                )
            )
        ).all()
    )
    ledger = list(
        (
            await db.scalars(
                select(RewardTransaction).where(
                    RewardTransaction.claim_id == claim.id
                )
            )
        ).all()
    )
    events = list(
        (
            await db.scalars(
                select(RewardCampaignEventOutbox).where(
                    RewardCampaignEventOutbox.campaign_id == case["campaign"].id,
                    RewardCampaignEventOutbox.event_type == "REWARDS_EXHAUSTED",
                )
            )
        ).all()
    )

    assert claim.status == RewardClaimStatus.FULFILLED
    assert claim.fulfilled_at is not None
    assert wallet is not None
    assert wallet.balance == Decimal("25.00")
    assert len(wallet_transactions) == 1
    assert len(ledger) == 2
    assert case["campaign"].reserved_budget == Decimal("0.00")
    assert case["campaign"].spent_budget == Decimal("10.00")
    assert case["campaign"].is_active is False
    assert len(events) == 1


@pytest.mark.asyncio
async def test_same_order_retry_returns_existing_claim_without_duplicate_credit(db):
    case = await _setup_case(db, max_winners=1)

    first = await allocate_automatic_reward(
        db,
        campaign_id=case["campaign"].id,
        customer_id=case["customer"].id,
        order_id=case["order"].id,
    )
    second = await allocate_automatic_reward(
        db,
        campaign_id=case["campaign"].id,
        customer_id=case["customer"].id,
        order_id=case["order"].id,
    )

    transactions = list(
        (
            await db.scalars(
                select(WalletTransaction).where(
                    WalletTransaction.source_id == first.id
                )
            )
        ).all()
    )
    claims = list(
        (
            await db.scalars(
                select(RewardClaim).where(
                    RewardClaim.campaign_id == case["campaign"].id,
                    RewardClaim.customer_id == case["customer"].id,
                )
            )
        ).all()
    )

    assert first.id == second.id
    assert len(claims) == 1
    assert len(transactions) == 1


@pytest.mark.asyncio
async def test_product_reward_creates_one_delivery_and_outbox(db, catalog):
    case = await _setup_case(
        db,
        reward_type=RewardType.FREE_ADDON,
        catalog=catalog,
    )

    claim = await allocate_automatic_reward(
        db,
        campaign_id=case["campaign"].id,
        customer_id=case["customer"].id,
        order_id=case["order"].id,
    )
    retry_claim = await allocate_automatic_reward(
        db,
        campaign_id=case["campaign"].id,
        customer_id=case["customer"].id,
        order_id=case["order"].id,
    )

    delivery = await db.scalar(
        select(RewardDelivery).where(RewardDelivery.claim_id == claim.id)
    )
    delivery_count = await db.scalar(
        select(func.count(RewardDelivery.id)).where(
            RewardDelivery.claim_id == claim.id
        )
    )
    outbox_count = await db.scalar(
        select(func.count(RewardDeliveryOutbox.id)).where(
            RewardDeliveryOutbox.claim_id == claim.id
        )
    )
    outbox = await db.scalar(
        select(RewardDeliveryOutbox).where(
            RewardDeliveryOutbox.claim_id == claim.id
        )
    )

    assert claim.status == RewardClaimStatus.AWARDED
    assert retry_claim.id == claim.id
    assert delivery is not None
    assert delivery.status == "pending"
    assert outbox is not None
    assert outbox.status == "pending"
    assert delivery_count == 1
    assert outbox_count == 1


@pytest.mark.asyncio
async def test_insufficient_budget_does_not_create_claim_or_spend(db):
    case = await _setup_case(
        db,
        budget=Decimal("5.00"),
        reward_cost=Decimal("10.00"),
    )

    with pytest.raises(HTTPException) as exc:
        await allocate_automatic_reward(
            db,
            campaign_id=case["campaign"].id,
            customer_id=case["customer"].id,
            order_id=case["order"].id,
        )

    assert exc.value.status_code == 409
    claim = await db.scalar(
        select(RewardClaim).where(
            RewardClaim.campaign_id == case["campaign"].id
        )
    )
    assert claim is None
    assert case["campaign"].reserved_budget == Decimal("0.00")
    assert case["campaign"].spent_budget == Decimal("0.00")


@pytest.mark.asyncio
async def test_non_completed_order_is_rejected(db):
    case = await _setup_case(db)
    case["order"].status = OrderStatus.PAID
    case["order"].completed_at = None
    await db.flush()

    with pytest.raises(HTTPException) as exc:
        await allocate_automatic_reward(
            db,
            campaign_id=case["campaign"].id,
            customer_id=case["customer"].id,
            order_id=case["order"].id,
        )

    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_order_completed_outside_campaign_window_is_rejected(db):
    case = await _setup_case(db)
    case["order"].completed_at = case["campaign"].ends_at + timedelta(seconds=1)
    await db.flush()

    with pytest.raises(HTTPException) as exc:
        await allocate_automatic_reward(
            db,
            campaign_id=case["campaign"].id,
            customer_id=case["customer"].id,
            order_id=case["order"].id,
        )

    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_concurrent_allocations_cannot_exceed_final_winner_slot(
    db, session_factory
):
    import asyncio

    case = await _setup_case(db, max_winners=1)

    second_customer = Customer(full_name="Second Allocation Customer")
    db.add(second_customer)
    await db.flush()

    second_order = Order(
        order_number=f"AL{uuid.uuid4().hex[:10]}",
        customer_id=second_customer.id,
        status=OrderStatus.COMPLETED,
        completed_at=case["now"] - timedelta(minutes=30),
        subtotal_amount=Decimal("10.00"),
        discount_amount=Decimal("0.00"),
        total_amount=Decimal("10.00"),
        expires_at=case["now"] + timedelta(days=1),
        currency="ETB",
    )
    db.add_all([second_customer, second_order])
    await db.commit()

    async def attempt(customer_id, order_id):
        async with session_factory() as session:
            try:
                claim = await allocate_automatic_reward(
                    session,
                    campaign_id=case["campaign"].id,
                    customer_id=customer_id,
                    order_id=order_id,
                )
                await session.commit()
                return ("allocated", claim.id)
            except HTTPException as exc:
                await session.rollback()
                return ("rejected", exc.status_code)

    results = await asyncio.gather(
        attempt(case["customer"].id, case["order"].id),
        attempt(second_customer.id, second_order.id),
    )

    assert sum(result[0] == "allocated" for result in results) == 1
    assert sum(result == ("rejected", 409) for result in results) == 1

    claims = list(
        (
            await db.scalars(
                select(RewardClaim).where(
                    RewardClaim.campaign_id == case["campaign"].id
                )
            )
        ).all()
    )
    events = list(
        (
            await db.scalars(
                select(RewardCampaignEventOutbox).where(
                    RewardCampaignEventOutbox.campaign_id == case["campaign"].id,
                    RewardCampaignEventOutbox.event_type == "REWARDS_EXHAUSTED",
                )
            )
        ).all()
    )

    assert len(claims) == 1
    assert len(events) == 1

    await db.refresh(case["campaign"])
    assert case["campaign"].is_active is False
    assert case["campaign"].spent_budget == Decimal("10.00")
    assert case["campaign"].reserved_budget == Decimal("0.00")


@pytest.mark.asyncio
async def test_wallet_failure_rollback_leaves_no_partial_allocation(
    db, monkeypatch
):
    import app.services.reward_allocation as allocation_service

    case = await _setup_case(db, max_winners=1)
    campaign_id = case["campaign"].id
    await db.commit()

    async def fail_wallet_credit(*args, **kwargs):
        raise RuntimeError("Simulated wallet posting failure")

    monkeypatch.setattr(
        allocation_service,
        "post_wallet_transaction",
        fail_wallet_credit,
    )

    with pytest.raises(RuntimeError, match="Simulated wallet posting failure"):
        await allocate_automatic_reward(
            db,
            campaign_id=case["campaign"].id,
            customer_id=case["customer"].id,
            order_id=case["order"].id,
        )

    # The service does not own the transaction; the caller must roll it back.
    await db.rollback()

    claim_count = await db.scalar(
        select(func.count(RewardClaim.id)).where(
            RewardClaim.campaign_id == campaign_id
        )
    )
    reward_transaction_count = await db.scalar(
        select(func.count(RewardTransaction.id)).where(
            RewardTransaction.campaign_id == campaign_id
        )
    )
    wallet_transaction_count = await db.scalar(
        select(func.count(WalletTransaction.id))
    )
    event_count = await db.scalar(
        select(func.count(RewardCampaignEventOutbox.id)).where(
            RewardCampaignEventOutbox.campaign_id == campaign_id
        )
    )

    campaign = await db.get(RewardCampaign, campaign_id)

    assert campaign is not None
    assert claim_count == 0
    assert reward_transaction_count == 0
    assert wallet_transaction_count == 0
    assert event_count == 0
    assert case["campaign"].reserved_budget == Decimal("0.00")
    assert case["campaign"].spent_budget == Decimal("0.00")
    assert case["campaign"].is_active is True


@pytest.mark.asyncio
async def test_delivery_creation_failure_rollback_leaves_no_partial_allocation(
    db, catalog, monkeypatch
):
    import app.services.reward_allocation as allocation_service

    case = await _setup_case(
        db,
        reward_type=RewardType.FREE_ADDON,
        catalog=catalog,
        max_winners=1,
    )
    campaign_id = case["campaign"].id
    await db.commit()

    async def fail_delivery(*args, **kwargs):
        raise RuntimeError("Simulated delivery creation failure")

    monkeypatch.setattr(
        allocation_service,
        "create_reward_delivery",
        fail_delivery,
    )

    with pytest.raises(RuntimeError, match="Simulated delivery creation failure"):
        await allocate_automatic_reward(
            db,
            campaign_id=campaign_id,
            customer_id=case["customer"].id,
            order_id=case["order"].id,
        )

    await db.rollback()

    claim_count = await db.scalar(
        select(func.count(RewardClaim.id)).where(
            RewardClaim.campaign_id == campaign_id
        )
    )
    reward_transaction_count = await db.scalar(
        select(func.count(RewardTransaction.id)).where(
            RewardTransaction.campaign_id == campaign_id
        )
    )
    delivery_count = await db.scalar(
        select(func.count(RewardDelivery.id))
    )
    delivery_outbox_count = await db.scalar(
        select(func.count(RewardDeliveryOutbox.id))
    )
    event_count = await db.scalar(
        select(func.count(RewardCampaignEventOutbox.id)).where(
            RewardCampaignEventOutbox.campaign_id == campaign_id
        )
    )
    campaign = await db.get(RewardCampaign, campaign_id)

    assert claim_count == 0
    assert reward_transaction_count == 0
    assert delivery_count == 0
    assert delivery_outbox_count == 0
    assert event_count == 0
    assert campaign is not None
    assert campaign.reserved_budget == Decimal("0.00")
    assert campaign.spent_budget == Decimal("0.00")
    assert campaign.is_active is True


@pytest.mark.asyncio
async def test_manual_delivery_confirmation_is_idempotent(db, catalog):
    case = await _setup_case(
        db,
        reward_type=RewardType.PHYSICAL_GIFT,
        catalog=catalog,
    )

    claim = await allocate_automatic_reward(
        db,
        campaign_id=case["campaign"].id,
        customer_id=case["customer"].id,
        order_id=case["order"].id,
    )

    confirmed = await confirm_reward_delivery(
        db,
        claim_id=claim.id,
        admin_id=case["admin"].id,
        delivery_reference="MANUAL-DELIVERY-001",
        delivery_notes="Handed over by administrator.",
    )
    first_fulfilled_at = confirmed.fulfilled_at

    repeated = await confirm_reward_delivery(
        db,
        claim_id=claim.id,
        admin_id=case["admin"].id,
        delivery_reference="SHOULD-NOT-OVERWRITE",
        delivery_notes="Repeated confirmation.",
    )

    delivery = await db.scalar(
        select(RewardDelivery).where(RewardDelivery.claim_id == claim.id)
    )
    delivery_count = await db.scalar(
        select(func.count(RewardDelivery.id)).where(
            RewardDelivery.claim_id == claim.id
        )
    )
    outbox_count = await db.scalar(
        select(func.count(RewardDeliveryOutbox.id)).where(
            RewardDeliveryOutbox.claim_id == claim.id
        )
    )

    assert confirmed.status == RewardClaimStatus.FULFILLED
    assert repeated.id == claim.id
    assert repeated.fulfilled_at == first_fulfilled_at
    assert confirmed.fulfilled_by == case["admin"].id
    assert delivery is not None
    assert delivery.status == "delivered"
    assert delivery.delivery_reference == "MANUAL-DELIVERY-001"
    assert delivery.delivery_notes == "Handed over by administrator."
    assert delivery_count == 1
    assert outbox_count == 1
