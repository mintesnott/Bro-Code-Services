import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.models import AdminUser, Customer
from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardCampaignDraw,
    RewardCampaignDrawWinner,
    RewardClaim,
    RewardClaimStatus,
    RewardDelivery,
    RewardTransaction,
    RewardType,
)
from app.services.lucky_draws import execute_lucky_draw
from app.services.reward_claims import confirm_reward_delivery
from app.services.rewards import create_customer_claim, reserve_budget
from tests.helpers import API, register_customer


async def _create_lucky_draw(db, catalog, *, ends_in_days=2):
    suffix = uuid.uuid4().hex[:10]
    admin = AdminUser(
        email=f"lucky-draw-{suffix}@test.local",
        full_name="Lucky Draw Admin",
        password_hash="test-hash",
        role="super_admin",
    )
    now = datetime.now(UTC)
    campaign = RewardCampaign(
        name=f"Lucky Draw {suffix}",
        campaign_type=CampaignType.LUCKY_DRAW,
        reward_type=RewardType.DRAW_ENTRY,
        reward_value=Decimal("0.00"),
        reward_cost=Decimal("10.00"),
        currency="ETB",
        max_winners=1,
        max_claims=3,
        reward_quantity=1,
        reward_product_id=catalog.p5.id,
        budget_limit=Decimal("10.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=ends_in_days),
        is_active=True,
        created_by=admin.id,
    )
    db.add_all([admin, campaign])
    await db.flush()

    await reserve_budget(
        db,
        campaign.id,
        campaign.reward_cost,
        created_by=admin.id,
        idempotency_key=f"campaign:{campaign.id}:lucky-draw-prizes",
        note="Reserve maximum lucky-draw prize budget",
    )
    await db.commit()
    return admin, campaign


@pytest.mark.asyncio
async def test_customer_can_enter_lucky_draw_for_free_and_only_once(
    db, client, bot_h, catalog
):
    _, campaign = await _create_lucky_draw(db, catalog)
    customer_data = await register_customer(client, bot_h)
    customer_id = uuid.UUID(customer_data["id"])

    response = await client.post(
        f"{API}/bot/lucky-draws/{campaign.id}/enter",
        json={"telegram_id": 1001},
        headers=bot_h,
    )
    assert response.status_code == 200, response.text
    entry = response.json()

    assert entry["campaign_id"] == str(campaign.id)
    assert entry["status"] == RewardClaimStatus.RESERVED.value

    claim = await db.scalar(
        select(RewardClaim).where(
            RewardClaim.campaign_id == campaign.id,
            RewardClaim.customer_id == customer_id,
        )
    )
    await db.refresh(campaign)

    assert claim is not None
    assert claim.reserved_cost == Decimal("0.00")
    assert campaign.reserved_budget == Decimal("10.00")

    duplicate = await client.post(
        f"{API}/bot/lucky-draws/{campaign.id}/enter",
        json={"telegram_id": 1001},
        headers=bot_h,
    )
    assert duplicate.status_code == 409


@pytest.mark.asyncio
async def test_draw_selects_one_winner_and_creates_manual_delivery(
    db, catalog, monkeypatch
):
    admin, campaign = await _create_lucky_draw(db, catalog)
    customers = [
        Customer(full_name="Draw Customer One"),
        Customer(full_name="Draw Customer Two"),
        Customer(full_name="Draw Customer Three"),
    ]
    db.add_all(customers)
    await db.flush()

    claims = []
    for customer in customers:
        claim, _ = await create_customer_claim(db, campaign.id, customer.id)
        claims.append(claim)

    monkeypatch.setattr(
        "app.services.lucky_draws.secrets.choice",
        lambda entries: entries[1],
    )

    campaign.ends_at = datetime.now(UTC) - timedelta(minutes=1)
    await db.flush()

    draw, winner_claim_id = await execute_lucky_draw(
        db,
        campaign.id,
        admin.id,
    )
    await db.refresh(campaign)

    assert winner_claim_id == claims[1].id
    assert draw.eligible_entries_count == 3
    assert draw.winner_count == 1
    assert draw.selection_method == "secure_random_v1"
    assert campaign.is_active is False

    await db.refresh(claims[1])
    assert claims[1].status == RewardClaimStatus.AWARDED
    assert claims[0].status == RewardClaimStatus.EXPIRED
    assert claims[2].status == RewardClaimStatus.EXPIRED

    winner_record = await db.scalar(
        select(RewardCampaignDrawWinner).where(
            RewardCampaignDrawWinner.draw_id == draw.id
        )
    )
    delivery = await db.scalar(
        select(RewardDelivery).where(
            RewardDelivery.claim_id == claims[1].id
        )
    )
    await db.refresh(campaign)

    assert winner_record is not None
    assert winner_record.claim_id == claims[1].id
    assert winner_record.position == 1
    assert delivery is not None
    assert delivery.status == "pending"
    assert campaign.reserved_budget == Decimal("0.00")
    assert campaign.spent_budget == Decimal("10.00")

    transactions = list(
        (
            await db.scalars(
                select(RewardTransaction).where(
                    RewardTransaction.campaign_id == campaign.id
                )
            )
        ).all()
    )
    assert len(transactions) == 2

    fulfilled = await confirm_reward_delivery(
        db,
        claims[1].id,
        admin.id,
        delivery_reference="TEST-DELIVERY-001",
        delivery_details={
            delivery.product_input_fields_snapshot[0]["key"]: "+251911000000",
        },
    )
    assert fulfilled.status == RewardClaimStatus.FULFILLED

    with pytest.raises(HTTPException) as exc:
        await execute_lucky_draw(db, campaign.id, admin.id)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_draw_with_no_entries_records_empty_draw_and_releases_budget(
    db, catalog
):
    admin, campaign = await _create_lucky_draw(db, catalog)

    catalog.p5.stock_quantity = 0
    campaign.ends_at = datetime.now(UTC) - timedelta(minutes=1)
    await db.flush()

    draw, winner_claim_id = await execute_lucky_draw(
        db,
        campaign.id,
        admin.id,
    )
    await db.refresh(campaign)

    assert winner_claim_id is None
    assert draw.eligible_entries_count == 0
    assert draw.winner_count == 0
    assert campaign.is_active is False
    assert campaign.reserved_budget == Decimal("0.00")
    assert campaign.spent_budget == Decimal("0.00")

    draw_count = await db.scalar(
        select(RewardCampaignDraw).where(
            RewardCampaignDraw.campaign_id == campaign.id
        )
    )
    assert draw_count is not None

    transactions = list(
        (
            await db.scalars(
                select(RewardTransaction).where(
                    RewardTransaction.campaign_id == campaign.id
                )
            )
        ).all()
    )
    assert len(transactions) == 2

    with pytest.raises(HTTPException) as exc:
        await execute_lucky_draw(db, campaign.id, admin.id)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_draw_rejects_campaign_that_was_never_activated(db, catalog):
    suffix = uuid.uuid4().hex[:10]
    admin = AdminUser(
        email=f"unactivated-{suffix}@test.local",
        full_name="Unactivated Admin",
        password_hash="test-hash",
        role="super_admin",
    )
    now = datetime.now(UTC)
    campaign = RewardCampaign(
        name=f"Unactivated Draw {suffix}",
        campaign_type=CampaignType.LUCKY_DRAW,
        reward_type=RewardType.DRAW_ENTRY,
        reward_value=Decimal("0.00"),
        reward_cost=Decimal("10.00"),
        currency="ETB",
        max_winners=1,
        max_claims=3,
        reward_quantity=1,
        reward_product_id=catalog.p5.id,
        budget_limit=Decimal("10.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=2),
        ends_at=now - timedelta(days=1),
        is_active=False,
        created_by=admin.id,
    )
    db.add_all([admin, campaign])
    await db.flush()

    with pytest.raises(HTTPException) as exc:
        await execute_lucky_draw(db, campaign.id, admin.id)

    assert exc.value.status_code == 409
    assert "never activated" in exc.value.detail



@pytest.mark.asyncio
async def test_concurrent_lucky_draw_finalization_executes_exactly_once(
    db, session_factory, catalog, monkeypatch
):
    from sqlalchemy import func

    admin, campaign = await _create_lucky_draw(db, catalog)

    customers = [
        Customer(full_name="Concurrent Draw Customer One"),
        Customer(full_name="Concurrent Draw Customer Two"),
    ]
    db.add_all(customers)
    await db.flush()

    for customer in customers:
        await create_customer_claim(db, campaign.id, customer.id)

    campaign.ends_at = datetime.now(UTC) - timedelta(minutes=1)
    await db.commit()

    monkeypatch.setattr(
        "app.services.lucky_draws.secrets.choice",
        lambda entries: entries[0],
    )

    barrier = asyncio.Barrier(2)

    async def finalize():
        async with session_factory() as session:
            await barrier.wait()
            try:
                draw, winner_claim_id = await execute_lucky_draw(
                    session,
                    campaign.id,
                    admin.id,
                )
                await session.commit()
                return ("success", draw.id, winner_claim_id)
            except HTTPException as exc:
                await session.rollback()
                return ("conflict", exc.status_code)

    results = await asyncio.gather(finalize(), finalize())

    successes = [result for result in results if result[0] == "success"]
    conflicts = [result for result in results if result[0] == "conflict"]

    assert len(successes) == 1
    assert len(conflicts) == 1
    assert conflicts[0][1] == 409

    draw_count = await db.scalar(
        select(func.count(RewardCampaignDraw.id)).where(
            RewardCampaignDraw.campaign_id == campaign.id
        )
    )
    winner_count = await db.scalar(
        select(func.count(RewardCampaignDrawWinner.id)).where(
            RewardCampaignDrawWinner.draw_id == successes[0][1]
        )
    )
    delivery_count = await db.scalar(
        select(func.count(RewardDelivery.id)).where(
            RewardDelivery.claim_id == successes[0][2]
        )
    )
    transaction_count = await db.scalar(
        select(func.count(RewardTransaction.id)).where(
            RewardTransaction.campaign_id == campaign.id
        )
    )

    await db.refresh(campaign)

    assert draw_count == 1
    assert winner_count == 1
    assert delivery_count == 1
    assert transaction_count == 2
    assert campaign.is_active is False
    assert campaign.reserved_budget == Decimal("0.00")
    assert campaign.spent_budget == Decimal("10.00")
