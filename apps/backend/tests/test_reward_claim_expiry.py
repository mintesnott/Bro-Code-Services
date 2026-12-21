import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import AdminUser, Customer
from app.models.order import InventoryStatus, Order
from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
    RewardTransaction,
    RewardTransactionType,
)
from app.services.rewards import (
    expire_standalone_reward_claims,
    reserve_budget,
)


async def _create_expiry_case(db, name, *, expires_at, status=RewardClaimStatus.RESERVED, order_id=None):
    now = datetime.now(UTC)
    admin = AdminUser(
        email=f"{name.lower().replace(' ', '-')}-admin@example.local",
        full_name=f"{name} Admin",
        password_hash="test-hash",
        role="super_admin",
    )
    customer = Customer(full_name=f"{name} Customer")
    campaign = RewardCampaign(
        name=name,
        campaign_type=CampaignType.DISCOUNT,
        reward_type="fixed_amount",
        reward_value=Decimal("10.00"),
        reward_cost=Decimal("10.00"),
        currency="ETB",
        minimum_paid_orders=0,
        referrals_required=1,
        budget_limit=Decimal("100.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=2),
        ends_at=now + timedelta(days=30),
        is_active=True,
        created_by=admin.id,
    )
    db.add_all([admin, customer, campaign])
    await db.flush()

    claim = RewardClaim(
        campaign_id=campaign.id,
        customer_id=customer.id,
        status=status,
        reserved_cost=Decimal("10.00"),
        actual_cost=Decimal("0.00"),
        order_id=order_id,
        expires_at=expires_at,
        claimed_at=now - timedelta(days=1),
    )
    db.add(claim)
    await db.flush()

    if status in (RewardClaimStatus.RESERVED, RewardClaimStatus.APPROVED):
        await reserve_budget(
            db,
            campaign.id,
            Decimal("10.00"),
            claim_id=claim.id,
            customer_id=customer.id,
            idempotency_key=f"claim:{claim.id}:test-reserve",
        )

    return campaign, claim


@pytest.mark.asyncio
async def test_expiry_releases_standalone_reservation_once(db):
    now = datetime.now(UTC)
    campaign, claim = await _create_expiry_case(
        db,
        "Expiry Release",
        expires_at=now - timedelta(minutes=1),
    )

    expired = await expire_standalone_reward_claims(db, now=now)

    await db.refresh(campaign)
    await db.refresh(claim)

    releases = list(
        (
            await db.scalars(
                select(RewardTransaction).where(
                    RewardTransaction.claim_id == claim.id,
                    RewardTransaction.transaction_type == RewardTransactionType.RELEASE,
                )
            )
        ).all()
    )

    assert expired == 1
    assert claim.status == RewardClaimStatus.EXPIRED
    assert campaign.reserved_budget == Decimal("0.00")
    assert len(releases) == 1
    assert releases[0].amount == Decimal("10.00")
    assert releases[0].idempotency_key == f"claim:{claim.id}:expire"

    second_run = await expire_standalone_reward_claims(db, now=now)
    assert second_run == 0

    releases_after_retry = list(
        (
            await db.scalars(
                select(RewardTransaction).where(
                    RewardTransaction.claim_id == claim.id,
                    RewardTransaction.transaction_type == RewardTransactionType.RELEASE,
                )
            )
        ).all()
    )
    assert len(releases_after_retry) == 1


@pytest.mark.asyncio
async def test_expiry_skips_future_standalone_reservation(db):
    now = datetime.now(UTC)
    campaign, claim = await _create_expiry_case(
        db,
        "Future Claim",
        expires_at=now + timedelta(minutes=5),
    )

    expired = await expire_standalone_reward_claims(db, now=now)

    await db.refresh(campaign)
    await db.refresh(claim)

    assert expired == 0
    assert claim.status == RewardClaimStatus.RESERVED
    assert campaign.reserved_budget == Decimal("10.00")


@pytest.mark.asyncio
async def test_expiry_skips_order_bound_reservation(db):
    now = datetime.now(UTC)
    campaign, claim = await _create_expiry_case(
        db,
        "Order Bound Claim",
        expires_at=now - timedelta(minutes=5),
    )

    order = Order(
        order_number="EXP-ORDER-001",
        customer_id=claim.customer_id,
        total_amount=Decimal("10.00"),
        expires_at=now + timedelta(minutes=15),
        inventory_status=InventoryStatus.NOT_APPLICABLE,
    )
    db.add(order)
    await db.flush()

    claim.order_id = order.id
    await db.flush()

    expired = await expire_standalone_reward_claims(db, now=now)

    await db.refresh(campaign)
    await db.refresh(claim)

    assert expired == 0
    assert claim.status == RewardClaimStatus.RESERVED
    assert claim.order_id == order.id
    assert campaign.reserved_budget == Decimal("10.00")


@pytest.mark.asyncio
async def test_expiry_releases_approved_standalone_reservation(db):
    now = datetime.now(UTC)
    campaign, claim = await _create_expiry_case(
        db,
        "Approved Expiry",
        expires_at=now - timedelta(minutes=1),
        status=RewardClaimStatus.APPROVED,
    )

    expired = await expire_standalone_reward_claims(db, now=now)

    await db.refresh(campaign)
    await db.refresh(claim)

    releases = list(
        (
            await db.scalars(
                select(RewardTransaction).where(
                    RewardTransaction.claim_id == claim.id,
                    RewardTransaction.transaction_type == RewardTransactionType.RELEASE,
                )
            )
        ).all()
    )

    assert expired == 1
    assert claim.status == RewardClaimStatus.EXPIRED
    assert campaign.reserved_budget == Decimal("0.00")
    assert len(releases) == 1
    assert releases[0].amount == Decimal("10.00")


@pytest.mark.asyncio
async def test_concurrent_expiry_releases_reservation_only_once(db, session_factory):
    now = datetime.now(UTC)
    campaign, claim = await _create_expiry_case(
        db,
        "Concurrent Expiry",
        expires_at=now - timedelta(minutes=1),
    )
    await db.commit()

    async def run_expiry():
        async with session_factory() as session:
            try:
                expired = await expire_standalone_reward_claims(
                    session,
                    now=now,
                )
                await session.commit()
                return expired
            except Exception:
                await session.rollback()
                raise

    results = await asyncio.gather(
        run_expiry(),
        run_expiry(),
    )

    await db.refresh(campaign)
    await db.refresh(claim)

    releases = list(
        (
            await db.scalars(
                select(RewardTransaction).where(
                    RewardTransaction.claim_id == claim.id,
                    RewardTransaction.transaction_type == RewardTransactionType.RELEASE,
                )
            )
        ).all()
    )

    assert sum(results) == 1
    assert claim.status == RewardClaimStatus.EXPIRED
    assert campaign.reserved_budget == Decimal("0.00")
    assert len(releases) == 1
    assert releases[0].amount == Decimal("10.00")


@pytest.mark.parametrize(
    "status",
    [
        RewardClaimStatus.AWARDED,
        RewardClaimStatus.REDEEMED,
        RewardClaimStatus.LATE_REDEEMED,
        RewardClaimStatus.FULFILLED,
    ],
)
@pytest.mark.asyncio
async def test_expiry_preserves_awarded_and_completed_claims(db, status):
    now = datetime.now(UTC)
    campaign, claim = await _create_expiry_case(
        db,
        f"Protected {status.value}",
        expires_at=now - timedelta(minutes=1),
        status=status,
    )

    expired = await expire_standalone_reward_claims(db, now=now)

    await db.refresh(campaign)
    await db.refresh(claim)

    assert expired == 0
    assert claim.status == status
    assert campaign.reserved_budget == Decimal("0.00")


@pytest.mark.asyncio
async def test_expiry_rejects_naive_timestamp(db):
    with pytest.raises(ValueError, match="timezone-aware"):
        await expire_standalone_reward_claims(
            db,
            now=datetime(2026, 12, 21, 10, 0, 0),
        )


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
@pytest.mark.asyncio
async def test_expiry_rejects_invalid_batch_limit(db, limit):
    with pytest.raises(ValueError, match="positive integer"):
        await expire_standalone_reward_claims(
            db,
            now=datetime.now(UTC),
            limit=limit,
        )
