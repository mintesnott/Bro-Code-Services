import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models import AdminUser, Customer
from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
    RewardTransaction,
    RewardTransactionType,
    RewardType,
)
from app.services.rewards import create_customer_claim, reserve_budget


async def _create_campaign(db, name):
    admin = AdminUser(
        email=f"{name.lower().replace(' ', '-')}-admin@example.local",
        full_name=f"{name} Admin",
        password_hash="test-hash",
        role="super_admin",
    )

    now = datetime.now(UTC)
    campaign = RewardCampaign(
        name=name,
        campaign_type=CampaignType.REFERRAL,
        reward_type="free_addon",
        reward_value=Decimal("1.00"),
        reward_cost=Decimal("10.00"),
        currency="ETB",
        referrals_required=1,
        minimum_qualifying_order_amount=Decimal("5.00"),
        max_winners=10,
        budget_limit=Decimal("100.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=30),
        is_active=True,
        created_by=admin.id,
    )

    db.add_all([admin, campaign])
    await db.flush()
    return campaign


@pytest.mark.asyncio
async def test_identical_retry_returns_existing_transaction_without_double_reserve(db):
    campaign = await _create_campaign(db, "Idempotency Retry")

    first = await reserve_budget(
        db,
        campaign.id,
        Decimal("10.00"),
        idempotency_key="test-reserve-retry",
    )
    await db.flush()

    second = await reserve_budget(
        db,
        campaign.id,
        Decimal("10.00"),
        idempotency_key="test-reserve-retry",
    )

    await db.refresh(campaign)

    transactions = list(
        (
            await db.scalars(
                select(RewardTransaction).where(
                    RewardTransaction.idempotency_key == "test-reserve-retry"
                )
            )
        ).all()
    )

    assert first.id == second.id
    assert len(transactions) == 1
    assert campaign.reserved_budget == Decimal("10.00")


@pytest.mark.asyncio
async def test_reusing_key_with_different_amount_returns_conflict(db):
    campaign = await _create_campaign(db, "Idempotency Conflict")

    await reserve_budget(
        db,
        campaign.id,
        Decimal("10.00"),
        idempotency_key="test-reserve-conflict",
    )

    with pytest.raises(HTTPException) as exc:
        await reserve_budget(
            db,
            campaign.id,
            Decimal("20.00"),
            idempotency_key="test-reserve-conflict",
        )

    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_reusing_key_for_different_campaign_returns_conflict(db):
    first_campaign = await _create_campaign(db, "First Campaign")
    second_campaign = await _create_campaign(db, "Second Campaign")

    await reserve_budget(
        db,
        first_campaign.id,
        Decimal("10.00"),
        idempotency_key="test-cross-campaign-key",
    )

    with pytest.raises(HTTPException) as exc:
        await reserve_budget(
            db,
            second_campaign.id,
            Decimal("10.00"),
            idempotency_key="test-cross-campaign-key",
        )

    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_blank_idempotency_key_is_rejected(db):
    campaign = await _create_campaign(db, "Blank Key")

    with pytest.raises(HTTPException) as exc:
        await reserve_budget(
            db,
            campaign.id,
            Decimal("10.00"),
            idempotency_key="   ",
        )

    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_oversized_idempotency_key_is_rejected(db):
    campaign = await _create_campaign(db, "Oversized Key")

    with pytest.raises(HTTPException) as exc:
        await reserve_budget(
            db,
            campaign.id,
            Decimal("10.00"),
            idempotency_key="x" * 101,
        )

    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_missing_idempotency_key_remains_supported(db):
    campaign = await _create_campaign(db, "Optional Key")

    transaction = await reserve_budget(
        db,
        campaign.id,
        Decimal("10.00"),
    )

    assert transaction.id is not None
    assert transaction.idempotency_key is None
    assert campaign.reserved_budget == Decimal("10.00")


@pytest.mark.asyncio
async def test_concurrent_cross_campaign_key_reuse_is_serialized(
    db,
    session_factory,
):
    first_campaign = await _create_campaign(db, "Concurrent First")
    second_campaign = await _create_campaign(db, "Concurrent Second")
    await db.commit()

    shared_key = "concurrent-cross-campaign-key"

    async def attempt(campaign_id):
        async with session_factory() as session:
            try:
                transaction = await reserve_budget(
                    session,
                    campaign_id,
                    Decimal("10.00"),
                    idempotency_key=shared_key,
                )
                await session.commit()
                return ("success", transaction.id)
            except HTTPException as exc:
                await session.rollback()
                return ("http_error", exc.status_code)

    results = await asyncio.gather(
        attempt(first_campaign.id),
        attempt(second_campaign.id),
    )

    successes = [result for result in results if result[0] == "success"]
    conflicts = [
        result for result in results
        if result == ("http_error", 409)
    ]

    assert len(successes) == 1
    assert len(conflicts) == 1

    transactions = list(
        (
            await db.scalars(
                select(RewardTransaction).where(
                    RewardTransaction.idempotency_key == shared_key
                )
            )
        ).all()
    )

    assert len(transactions) == 1

    await db.refresh(first_campaign)
    await db.refresh(second_campaign)

    reserved_amounts = {
        first_campaign.id: first_campaign.reserved_budget,
        second_campaign.id: second_campaign.reserved_budget,
    }

    assert sorted(reserved_amounts.values()) == [
        Decimal("0.00"),
        Decimal("10.00"),
    ]



async def _create_claim_capacity_case(db, existing_status):
    now = datetime.now(UTC)

    campaign = RewardCampaign(
        name=f"Claim Capacity {existing_status.value}",
        campaign_type=CampaignType.DISCOUNT,
        reward_type=RewardType.FIXED_AMOUNT,
        reward_value=Decimal("1.00"),
        reward_cost=Decimal("0.00"),
        currency="ETB",
        minimum_paid_orders=0,
        referrals_required=1,
        max_claims=1,
        budget_limit=Decimal("100.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=30),
        is_active=True,
    )

    existing_customer = Customer(full_name="Existing Claim Customer")
    new_customer = Customer(full_name="New Claim Customer")

    db.add_all([campaign, existing_customer, new_customer])
    await db.flush()

    existing_claim = RewardClaim(
        campaign_id=campaign.id,
        customer_id=existing_customer.id,
        status=existing_status,
        reserved_cost=Decimal("0.00"),
        actual_cost=Decimal("0.00"),
        claimed_at=now,
    )
    db.add(existing_claim)
    await db.flush()

    return campaign, new_customer


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "existing_status",
    [
        RewardClaimStatus.AWARDED,
        RewardClaimStatus.LATE_RESERVED,
        RewardClaimStatus.LATE_REDEEMED,
    ],
)
async def test_customer_claim_capacity_includes_allocated_statuses(
    db,
    existing_status,
):
    campaign, new_customer = await _create_claim_capacity_case(
        db, existing_status
    )

    with pytest.raises(HTTPException) as exc:
        await create_customer_claim(db, campaign.id, new_customer.id)

    assert exc.value.status_code == 409
    assert exc.value.detail == "This campaign has reached its claim limit."


@pytest.mark.asyncio
async def test_cancelled_claim_does_not_consume_customer_claim_capacity(db):
    campaign, new_customer = await _create_claim_capacity_case(
        db, RewardClaimStatus.CANCELLED
    )

    new_claim, raw_code = await create_customer_claim(
        db, campaign.id, new_customer.id
    )

    assert new_claim.status == RewardClaimStatus.RESERVED
    assert new_claim.code_hash is not None
    assert raw_code
