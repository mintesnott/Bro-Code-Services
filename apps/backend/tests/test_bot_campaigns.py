import hashlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import Customer
from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardClaim,
    RewardTransaction,
    RewardTransactionType,
)
from tests.helpers import API, register_customer


async def _create_discount_campaign(db):
    now = datetime.now(UTC)
    campaign = RewardCampaign(
        name="Bot discount claim test",
        description="Test customer coupon claiming",
        campaign_type=CampaignType.DISCOUNT,
        reward_type="fixed_amount",
        reward_value=Decimal("5.00"),
        reward_cost=Decimal("5.00"),
        currency="ETB",
        minimum_paid_orders=0,
        referrals_required=3,
        max_claims=10,
        budget_limit=Decimal("100.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=7),
        is_active=True,
    )
    db.add(campaign)
    await db.commit()
    await db.refresh(campaign)
    return campaign


async def test_customer_can_claim_discount_campaign_and_receive_one_time_code(
    client, bot_h, db
):
    await register_customer(client, bot_h)
    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 1001)
    )
    campaign = await _create_discount_campaign(db)

    response = await client.post(
        f"{API}/bot/campaigns/{campaign.id}/claim",
        headers=bot_h,
        json={"telegram_id": 1001},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["campaign_id"] == str(campaign.id)
    assert body["status"] == "reserved"
    assert body["code"]
    assert body["expires_at"] is not None

    claim = await db.get(RewardClaim, body["claim_id"])
    assert claim is not None
    assert claim.customer_id == customer.id
    assert claim.code_hash == hashlib.sha256(
        body["code"].encode("utf-8")
    ).hexdigest()
    assert claim.code_hash != body["code"]

    await db.refresh(campaign)
    assert campaign.reserved_budget == Decimal("5.00")
    assert campaign.spent_budget == Decimal("0.00")

    transactions = (
        await db.scalars(
            select(RewardTransaction).where(
                RewardTransaction.claim_id == claim.id,
                RewardTransaction.transaction_type == RewardTransactionType.RESERVE,
            )
        )
    ).all()
    assert len(transactions) == 1
    assert transactions[0].amount == Decimal("5.00")


async def test_customer_cannot_claim_same_discount_campaign_twice(
    client, bot_h, db
):
    await register_customer(client, bot_h)
    campaign = await _create_discount_campaign(db)
    url = f"{API}/bot/campaigns/{campaign.id}/claim"
    payload = {"telegram_id": 1001}

    first = await client.post(url, headers=bot_h, json=payload)
    assert first.status_code == 200, first.text

    second = await client.post(url, headers=bot_h, json=payload)
    assert second.status_code == 409
    assert second.json()["detail"] == "You have already claimed this campaign."

    claims = (
        await db.scalars(
            select(RewardClaim).where(
                RewardClaim.campaign_id == campaign.id
            )
        )
    ).all()
    assert len(claims) == 1

    await db.refresh(campaign)
    assert campaign.reserved_budget == Decimal("5.00")


@pytest.mark.parametrize("campaign_type", ["referral", "milestone", "personal_gift"])
async def test_customer_claim_endpoint_rejects_non_discount_campaign_types(
    client, bot_h, db, campaign_type
):
    await register_customer(client, bot_h)
    now = datetime.now(UTC)
    campaign = RewardCampaign(
        name="Non-discount campaign",
        campaign_type=CampaignType(campaign_type),
        reward_type="store_credit",
        reward_value=Decimal("5.00"),
        reward_cost=Decimal("5.00"),
        currency="ETB",
        minimum_paid_orders=0,
        referrals_required=3,
        max_winners=1 if campaign_type in {"referral", "milestone"} else None,
        budget_limit=Decimal("100.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=7),
        is_active=True,
    )
    db.add(campaign)
    await db.commit()
    await db.refresh(campaign)

    response = await client.post(
        f"{API}/bot/campaigns/{campaign.id}/claim",
        headers=bot_h,
        json={"telegram_id": 1001},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "This endpoint only supports discount campaigns."
    )
