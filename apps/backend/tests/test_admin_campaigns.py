from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.models.rewards import CampaignType, RewardCampaign, RewardType
from tests.helpers import API


async def _create_discount_campaign(db):
    campaign = RewardCampaign(
        name="Original campaign",
        description="Original description",
        campaign_type=CampaignType.DISCOUNT,
        reward_type=RewardType.FIXED_AMOUNT,
        reward_value=Decimal("5.00"),
        reward_cost=Decimal("5.00"),
        currency="ETB",
        minimum_paid_orders=0,
        referrals_required=3,
        budget_limit=Decimal("100.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=datetime.now(UTC) + timedelta(days=1),
        is_active=False,
    )
    db.add(campaign)
    await db.commit()
    await db.refresh(campaign)
    return campaign


async def test_campaign_type_cannot_be_changed(client, db, admin_h):
    campaign = await _create_discount_campaign(db)

    response = await client.patch(
        f"{API}/admin/campaigns/{campaign.id}",
        json={"campaign_type": "REFERRAL"},
        headers=admin_h,
    )

    assert response.status_code == 422, response.text

    await db.refresh(campaign)
    assert campaign.campaign_type == CampaignType.DISCOUNT


async def test_campaign_type_cannot_be_changed_to_another_type(client, db, admin_h):
    campaign = await _create_discount_campaign(db)

    response = await client.patch(
        f"{API}/admin/campaigns/{campaign.id}",
        json={"campaign_type": "LUCKY_DRAW"},
        headers=admin_h,
    )

    assert response.status_code == 422, response.text

    await db.refresh(campaign)
    assert campaign.campaign_type == CampaignType.DISCOUNT


async def test_other_campaign_fields_remain_editable(client, db, admin_h):
    campaign = await _create_discount_campaign(db)

    response = await client.patch(
        f"{API}/admin/campaigns/{campaign.id}",
        json={
            "name": "Updated campaign",
            "description": "Updated description",
        },
        headers=admin_h,
    )

    assert response.status_code == 200, response.text
    assert response.json()["name"] == "Updated campaign"
    assert response.json()["description"] == "Updated description"
    assert response.json()["campaign_type"] == CampaignType.DISCOUNT.value

    await db.refresh(campaign)
    assert campaign.campaign_type == CampaignType.DISCOUNT
    assert campaign.name == "Updated campaign"
