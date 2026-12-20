import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.models import AdminUser, Customer
from app.models.order import Order, OrderStatus
from app.models.reward_notification import RewardCustomerNotificationOutbox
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
from app.services.milestones import qualify_milestone_rewards_for_completed_order
from app.services.reward_allocation import allocate_automatic_reward
from app.services.reward_claims import confirm_reward_delivery
from tests.helpers import API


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
    case['customer'].telegram_id = 123456789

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

    notifications = list((await db.scalars(
        select(RewardCustomerNotificationOutbox).where(
            RewardCustomerNotificationOutbox.claim_id == first.id
        )
    )).all())

    assert first.id == second.id
    assert len(claims) == 1
    assert len(transactions) == 1
    assert len(notifications) == 1
    assert notifications[0].event_type == 'milestone_reward_issued'
    assert notifications[0].recipient_telegram_id == 123456789
    assert notifications[0].payload['delivery_pending'] is False


@pytest.mark.asyncio
async def test_reward_allocation_without_telegram_id_skips_notification(db):
    case = await _setup_case(db)
    assert case["customer"].telegram_id is None

    claim = await allocate_automatic_reward(
        db,
        campaign_id=case["campaign"].id,
        customer_id=case["customer"].id,
        order_id=case["order"].id,
    )

    claims = list((await db.scalars(
        select(RewardClaim).where(
            RewardClaim.campaign_id == case["campaign"].id,
            RewardClaim.customer_id == case["customer"].id,
        )
    )).all())
    notifications = list((await db.scalars(
        select(RewardCustomerNotificationOutbox).where(
            RewardCustomerNotificationOutbox.claim_id == claim.id
        )
    )).all())

    assert claim.status == RewardClaimStatus.FULFILLED
    assert len(claims) == 1
    assert notifications == []


@pytest.mark.asyncio
async def test_product_reward_creates_one_delivery_and_outbox(db, catalog):
    case = await _setup_case(
        db,
        reward_type=RewardType.FREE_ADDON,
        catalog=catalog,
    )
    case['customer'].telegram_id = 987654321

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
    notifications = list((await db.scalars(
        select(RewardCustomerNotificationOutbox).where(
            RewardCustomerNotificationOutbox.claim_id == claim.id
        )
    )).all())

    assert delivery_count == 1
    assert outbox_count == 1
    assert len(notifications) == 1
    assert notifications[0].event_type == 'milestone_reward_issued'
    assert notifications[0].recipient_telegram_id == 987654321
    assert notifications[0].payload['product_name'] == delivery.product_name_snapshot
    assert notifications[0].payload['delivery_pending'] is True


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
        reward_type=RewardType.FREE_ADDON,
        catalog=catalog,
    )

    claim = await allocate_automatic_reward(
        db,
        campaign_id=case["campaign"].id,
        customer_id=case["customer"].id,
        order_id=case["order"].id,
    )

    phone_field = next(
        field
        for field in catalog.p5.input_fields
        if field.get("required", True)
    )
    confirmed = await confirm_reward_delivery(
        db,
        claim_id=claim.id,
        admin_id=case["admin"].id,
        delivery_reference="MANUAL-DELIVERY-001",
        delivery_notes="Handed over by administrator.",
        delivery_details={phone_field["key"]: "+251911123456"},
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


async def test_milestone_reward_is_issued_only_after_completed_order_threshold(db):
    case = await _setup_case(db, max_winners=1)
    first_order = case["order"]

    # The customer's first completed order must not reach a threshold of two.
    first_result = await qualify_milestone_rewards_for_completed_order(db, first_order)
    assert first_result == 0

    claims_before = await db.scalar(
        select(func.count(RewardClaim.id)).where(
            RewardClaim.campaign_id == case["campaign"].id
        )
    )
    assert claims_before == 0

    # Their second completed order reaches the milestone.
    second_order = Order(
        order_number=f"AL2{uuid.uuid4().hex[:10]}",
        customer_id=case["customer"].id,
        status=OrderStatus.COMPLETED,
        completed_at=case["now"],
        subtotal_amount=Decimal("10.00"),
        discount_amount=Decimal("0.00"),
        total_amount=Decimal("10.00"),
        expires_at=case["now"] + timedelta(days=1),
        currency="ETB",
    )
    db.add(second_order)
    await db.flush()

    second_result = await qualify_milestone_rewards_for_completed_order(
        db, second_order
    )
    assert second_result == 1

    claim = await db.scalar(
        select(RewardClaim).where(
            RewardClaim.campaign_id == case["campaign"].id,
            RewardClaim.customer_id == case["customer"].id,
        )
    )
    assert claim is not None
    assert claim.order_id == second_order.id
    assert claim.status == RewardClaimStatus.FULFILLED

    wallet_transactions = list(
        (
            await db.scalars(
                select(WalletTransaction).where(WalletTransaction.source_id == claim.id)
            )
        ).all()
    )
    assert len(wallet_transactions) == 1

    await db.refresh(case["campaign"])
    assert case["campaign"].is_active is False
    assert case["campaign"].spent_budget == Decimal("10.00")


@pytest.mark.asyncio
async def test_milestone_ignores_paid_orders_until_they_are_completed(db):
    case = await _setup_case(db, max_winners=1)

    paid_order = Order(
        order_number=f"PAID{uuid.uuid4().hex[:10]}",
        customer_id=case["customer"].id,
        status=OrderStatus.PAID,
        completed_at=None,
        subtotal_amount=Decimal("10.00"),
        discount_amount=Decimal("0.00"),
        total_amount=Decimal("10.00"),
        expires_at=case["now"] + timedelta(days=1),
        currency="ETB",
    )
    db.add(paid_order)
    await db.flush()

    # A PAID order does not count as the customer's second completed order.
    result = await qualify_milestone_rewards_for_completed_order(db, case["order"])
    assert result == 0

    claim_count = await db.scalar(
        select(func.count(RewardClaim.id)).where(
            RewardClaim.campaign_id == case["campaign"].id
        )
    )
    assert claim_count == 0

    # Only after the order actually becomes COMPLETED does the threshold qualify.
    paid_order.status = OrderStatus.COMPLETED
    paid_order.completed_at = case["now"]

    result = await qualify_milestone_rewards_for_completed_order(db, paid_order)
    assert result == 1

    claim = await db.scalar(
        select(RewardClaim).where(
            RewardClaim.campaign_id == case["campaign"].id,
            RewardClaim.customer_id == case["customer"].id,
        )
    )
    assert claim is not None
    assert claim.order_id == paid_order.id


@pytest.mark.asyncio
async def test_milestone_allocates_rewards_in_first_come_first_served_order(db):
    case = await _setup_case(db, max_winners=2)
    now = case["now"]
    campaign = case["campaign"]

    # The fixture customer reaches the threshold first.
    first_customer = case["customer"]
    first_qualifying_order = Order(
        order_number=f"FCFS1{uuid.uuid4().hex[:8]}",
        customer_id=first_customer.id,
        status=OrderStatus.COMPLETED,
        completed_at=now - timedelta(minutes=40),
        subtotal_amount=Decimal("10.00"),
        discount_amount=Decimal("0.00"),
        total_amount=Decimal("10.00"),
        expires_at=now + timedelta(days=1),
        currency="ETB",
    )
    db.add(first_qualifying_order)

    second_customer = Customer(full_name="FCFS Second Customer")
    third_customer = Customer(full_name="FCFS Third Customer")
    db.add_all([second_customer, third_customer])
    await db.flush()

    async def add_completed_order(customer_id, suffix, completed_at):
        order = Order(
            order_number=f"FCFS{suffix}{uuid.uuid4().hex[:8]}",
            customer_id=customer_id,
            status=OrderStatus.COMPLETED,
            completed_at=completed_at,
            subtotal_amount=Decimal("10.00"),
            discount_amount=Decimal("0.00"),
            total_amount=Decimal("10.00"),
            expires_at=now + timedelta(days=1),
            currency="ETB",
        )
        db.add(order)
        await db.flush()
        return order

    # Each new customer has an earlier first order and a later qualifying order.
    await add_completed_order(second_customer.id, "2A", now - timedelta(minutes=50))
    second_qualifying_order = await add_completed_order(
        second_customer.id, "2B", now - timedelta(minutes=20)
    )

    await add_completed_order(third_customer.id, "3A", now - timedelta(minutes=30))
    third_qualifying_order = await add_completed_order(
        third_customer.id, "3B", now - timedelta(minutes=10)
    )

    await db.flush()

    # Processing the latest completion must still allocate earlier qualifiers first.
    result = await qualify_milestone_rewards_for_completed_order(
        db, third_qualifying_order
    )
    assert result == 2

    claims = list(
        (
            await db.scalars(
                select(RewardClaim)
                .where(RewardClaim.campaign_id == campaign.id)
                .order_by(RewardClaim.created_at, RewardClaim.id)
            )
        ).all()
    )

    assert len(claims) == 2
    assert {claim.customer_id for claim in claims} == {
        first_customer.id,
        second_customer.id,
    }
    assert {claim.order_id for claim in claims} == {
        first_qualifying_order.id,
        second_qualifying_order.id,
    }

    await db.refresh(campaign)
    assert campaign.is_active is False


@pytest.mark.asyncio
async def test_milestone_excludes_blocked_customers(db):
    case = await _setup_case(db, max_winners=1)
    customer = case["customer"]
    customer.is_blocked = True

    second_order = Order(
        order_number=f"BLK{uuid.uuid4().hex[:10]}",
        customer_id=customer.id,
        status=OrderStatus.COMPLETED,
        completed_at=case["now"],
        subtotal_amount=Decimal("10.00"),
        discount_amount=Decimal("0.00"),
        total_amount=Decimal("10.00"),
        expires_at=case["now"] + timedelta(days=1),
        currency="ETB",
    )
    db.add(second_order)
    await db.flush()

    result = await qualify_milestone_rewards_for_completed_order(db, second_order)
    assert result == 0

    claim_count = await db.scalar(
        select(func.count(RewardClaim.id)).where(
            RewardClaim.campaign_id == case["campaign"].id
        )
    )
    assert claim_count == 0

    await db.refresh(case["campaign"])
    assert case["campaign"].is_active is True


@pytest.mark.asyncio
async def test_milestone_respects_campaign_window_and_currency(db):
    case = await _setup_case(db, max_winners=1)
    campaign = case["campaign"]
    customer = case["customer"]
    now = case["now"]

    # Move the fixture order outside the campaign window.
    case["order"].completed_at = campaign.starts_at - timedelta(seconds=1)

    # A second completed order in the campaign window but another currency
    # must not combine with the outside-window order.
    wrong_currency_order = Order(
        order_number=f"CUR{uuid.uuid4().hex[:10]}",
        customer_id=customer.id,
        status=OrderStatus.COMPLETED,
        completed_at=now,
        subtotal_amount=Decimal("10.00"),
        discount_amount=Decimal("0.00"),
        total_amount=Decimal("10.00"),
        expires_at=now + timedelta(days=1),
        currency="USD",
    )
    db.add(wrong_currency_order)
    await db.flush()

    result = await qualify_milestone_rewards_for_completed_order(
        db, wrong_currency_order
    )
    assert result == 0

    # Even a second ETB order cannot qualify because the first order is outside
    # the campaign's start boundary.
    valid_currency_order = Order(
        order_number=f"WIN{uuid.uuid4().hex[:10]}",
        customer_id=customer.id,
        status=OrderStatus.COMPLETED,
        completed_at=now + timedelta(minutes=1),
        subtotal_amount=Decimal("10.00"),
        discount_amount=Decimal("0.00"),
        total_amount=Decimal("10.00"),
        expires_at=now + timedelta(days=1),
        currency="ETB",
    )
    db.add(valid_currency_order)
    await db.flush()

    result = await qualify_milestone_rewards_for_completed_order(
        db, valid_currency_order
    )
    assert result == 0

    claim_count = await db.scalar(
        select(func.count(RewardClaim.id)).where(RewardClaim.campaign_id == campaign.id)
    )
    assert claim_count == 0



@pytest.mark.asyncio
async def test_concurrent_milestone_completions_issue_one_reward_per_customer(
    db, session_factory
):
    import asyncio

    case = await _setup_case(db, max_winners=1)
    customer_id = case["customer"].id
    campaign_id = case["campaign"].id
    now = case["now"]

    orders = [
        Order(
            order_number=f"MILESTONE{uuid.uuid4().hex[:10]}",
            customer_id=customer_id,
            status=OrderStatus.PAID,
            completed_at=None,
            subtotal_amount=Decimal("10.00"),
            discount_amount=Decimal("0.00"),
            total_amount=Decimal("10.00"),
            expires_at=now + timedelta(days=1),
            currency="ETB",
        )
        for _ in range(2)
    ]
    db.add_all(orders)
    await db.commit()

    order_ids = [order.id for order in orders]
    barrier = asyncio.Barrier(2)

    async def complete_order(order_id):
        async with session_factory() as session:
            order = await session.get(Order, order_id)
            assert order is not None

            order.status = OrderStatus.COMPLETED
            order.completed_at = datetime.now(UTC)
            await session.flush()
            await barrier.wait()

            try:
                issued = await qualify_milestone_rewards_for_completed_order(
                    session, order
                )
                await session.commit()
                return issued
            except Exception:
                await session.rollback()
                raise

    results = await asyncio.gather(
        *(complete_order(order_id) for order_id in order_ids)
    )

    assert sum(results) == 1

    claims = list(
        (
            await db.scalars(
                select(RewardClaim).where(
                    RewardClaim.campaign_id == campaign_id,
                    RewardClaim.customer_id == customer_id,
                )
            )
        ).all()
    )
    assert len(claims) == 1
    assert claims[0].order_id in order_ids
    assert claims[0].status == RewardClaimStatus.FULFILLED

    wallet_transactions = list(
        (
            await db.scalars(
                select(WalletTransaction).where(
                    WalletTransaction.source_id == claims[0].id
                )
            )
        ).all()
    )
    assert len(wallet_transactions) == 1

    await db.refresh(case["campaign"])
    assert case["campaign"].spent_budget == Decimal("10.00")
    assert case["campaign"].reserved_budget == Decimal("0.00")
    assert case["campaign"].is_active is False

@pytest.mark.asyncio
async def test_admin_milestone_progress_shows_in_progress_and_allocated(
    client, db, admin_h
):
    case = await _setup_case(db)
    await db.commit()

    response = await client.get(
        f"{API}/admin/reward-claims/milestones",
        headers=admin_h,
    )

    assert response.status_code == 200, response.text
    progress = next(
        item
        for item in response.json()
        if item["campaign_id"] == str(case["campaign"].id)
    )
    assert progress["customer_id"] == str(case["customer"].id)
    assert progress["completed_order_count"] == 1
    assert progress["qualifying_order_id"] is None
    assert progress["qualified_at"] is None
    assert progress["reward_claim"] is None
    assert progress["allocation_status"] == "in_progress"

    second_order = Order(
        order_number=f"MILESTONE{uuid.uuid4().hex[:10]}",
        customer_id=case["customer"].id,
        status=OrderStatus.COMPLETED,
        completed_at=case["now"],
        subtotal_amount=Decimal("10.00"),
        discount_amount=Decimal("0.00"),
        total_amount=Decimal("10.00"),
        expires_at=case["now"] + timedelta(days=1),
        currency="ETB",
    )
    db.add(second_order)
    await db.flush()

    issued = await qualify_milestone_rewards_for_completed_order(db, second_order)
    assert issued == 1
    await db.commit()

    response = await client.get(
        f"{API}/admin/reward-claims/milestones",
        params={"campaign_id": str(case["campaign"].id)},
        headers=admin_h,
    )

    assert response.status_code == 200, response.text
    progress = response.json()[0]
    assert progress["completed_order_count"] == 2
    assert progress["qualifying_order_id"] == str(second_order.id)
    assert progress["qualified_at"] is not None
    assert progress["reward_claim"]["status"] == RewardClaimStatus.FULFILLED.value
    assert progress["allocation_status"] == "allocated"


@pytest.mark.asyncio
async def test_admin_milestone_progress_reports_budget_blocked(
    client, db, admin_h
):
    case = await _setup_case(db, budget=Decimal("5.00"))

    second_order = Order(
        order_number=f"BUDGET{uuid.uuid4().hex[:10]}",
        customer_id=case["customer"].id,
        status=OrderStatus.COMPLETED,
        completed_at=case["now"],
        subtotal_amount=Decimal("10.00"),
        discount_amount=Decimal("0.00"),
        total_amount=Decimal("10.00"),
        expires_at=case["now"] + timedelta(days=1),
        currency="ETB",
    )
    db.add(second_order)
    await db.flush()

    issued = await qualify_milestone_rewards_for_completed_order(db, second_order)
    assert issued == 0
    await db.commit()

    response = await client.get(
        f"{API}/admin/reward-claims/milestones",
        params={"campaign_id": str(case["campaign"].id)},
        headers=admin_h,
    )

    assert response.status_code == 200, response.text
    progress = response.json()[0]
    assert progress["completed_order_count"] == 2
    assert progress["qualifying_order_id"] == str(second_order.id)
    assert progress["reward_claim"] is None
    assert progress["allocation_status"] == "budget_blocked"


@pytest.mark.asyncio
async def test_admin_milestone_progress_distinguishes_cancelled_claim(
    client, db, admin_h
):
    case = await _setup_case(db)
    claim = await allocate_automatic_reward(
        db,
        campaign_id=case["campaign"].id,
        customer_id=case["customer"].id,
        order_id=case["order"].id,
    )
    claim.status = RewardClaimStatus.CANCELLED
    await db.commit()

    response = await client.get(
        f"{API}/admin/reward-claims/milestones",
        params={"campaign_id": str(case["campaign"].id)},
        headers=admin_h,
    )

    assert response.status_code == 200, response.text
    progress = response.json()[0]
    assert progress["reward_claim"]["status"] == RewardClaimStatus.CANCELLED.value
    assert progress["allocation_status"] == "claim_exists"


@pytest.mark.asyncio
async def test_support_cannot_access_admin_milestone_progress(
    client, db, support_h
):
    await _setup_case(db)
    await db.commit()

    response = await client.get(
        f"{API}/admin/reward-claims/milestones",
        headers=support_h,
    )

    assert response.status_code == 403
