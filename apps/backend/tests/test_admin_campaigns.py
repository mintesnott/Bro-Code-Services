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


def _discount_campaign_payload(eligible_product_ids=None):
    return {
        "name": "Eligible product discount",
        "description": "Discount for selected products",
        "campaign_type": "discount",
        "reward_type": "fixed_amount",
        "reward_value": "5.00",
        "reward_cost": "5.00",
        "currency": "ETB",
        "minimum_paid_orders": 0,
        "referrals_required": 3,
        "eligible_product_ids": eligible_product_ids or [],
        "budget_limit": "100.00",
        "starts_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
    }


async def test_discount_campaign_can_select_eligible_products(
    client, catalog, admin_h
):
    response = await client.post(
        f"{API}/admin/campaigns",
        json=_discount_campaign_payload([str(catalog.p5.id)]),
        headers=admin_h,
    )

    assert response.status_code == 201, response.text
    assert response.json()["eligible_product_ids"] == [str(catalog.p5.id)]


async def test_discount_campaign_eligible_products_can_be_updated(
    client, db, catalog, admin_h
):
    campaign = await _create_discount_campaign(db)

    response = await client.patch(
        f"{API}/admin/campaigns/{campaign.id}",
        json={
            "eligible_product_ids": [
                str(catalog.p5.id),
                str(catalog.p10.id),
            ]
        },
        headers=admin_h,
    )

    assert response.status_code == 200, response.text
    assert set(response.json()["eligible_product_ids"]) == {
        str(catalog.p5.id),
        str(catalog.p10.id),
    }


async def test_discount_campaign_rejects_duplicate_eligible_products(
    client, catalog, admin_h
):
    product_id = str(catalog.p5.id)

    response = await client.post(
        f"{API}/admin/campaigns",
        json=_discount_campaign_payload([product_id, product_id]),
        headers=admin_h,
    )

    assert response.status_code == 422


def _milestone_campaign_payload(**overrides):
    payload = {
        "name": "Milestone campaign",
        "description": "Reward after completed orders",
        "campaign_type": "milestone",
        "reward_type": "store_credit",
        "reward_value": "5.00",
        "reward_cost": "5.00",
        "currency": "ETB",
        "minimum_paid_orders": 1,
        "referrals_required": 3,
        "max_winners": 3,
        "budget_limit": "5.00",
        "starts_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
    }
    payload.update(overrides)
    return payload


async def test_milestone_campaign_requires_max_winners(client, admin_h):
    response = await client.post(
        f"{API}/admin/campaigns",
        json=_milestone_campaign_payload(max_winners=None),
        headers=admin_h,
    )

    assert response.status_code == 422, response.text


async def test_milestone_campaign_can_have_budget_below_all_potential_rewards(
    client, admin_h
):
    response = await client.post(
        f"{API}/admin/campaigns",
        json=_milestone_campaign_payload(),
        headers=admin_h,
    )

    assert response.status_code == 201, response.text
    assert response.json()["max_winners"] == 3
    assert Decimal(response.json()["budget_limit"]) == Decimal("5.00")


async def test_milestone_campaign_winner_limit_cannot_be_removed(
    client, admin_h
):
    created = await client.post(
        f"{API}/admin/campaigns",
        json=_milestone_campaign_payload(),
        headers=admin_h,
    )
    assert created.status_code == 201, created.text

    response = await client.patch(
        f"{API}/admin/campaigns/{created.json()['id']}",
        json={"max_winners": None},
        headers=admin_h,
    )

    assert response.status_code == 422, response.text


async def test_non_discount_campaign_rejects_eligible_products(
    client, catalog, admin_h
):
    payload = {
        "name": "Milestone campaign",
        "description": "Milestone reward",
        "campaign_type": "milestone",
        "reward_type": "store_credit",
        "reward_value": "5.00",
        "reward_cost": "5.00",
        "currency": "ETB",
        "minimum_paid_orders": 1,
        "referrals_required": 3,
        "max_winners": 3,
        "eligible_product_ids": [str(catalog.p5.id)],
        "budget_limit": "100.00",
        "starts_at": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
    }

    response = await client.post(
        f"{API}/admin/campaigns",
        json=payload,
        headers=admin_h,
    )

    assert response.status_code == 422


async def test_campaign_creation_rejects_physical_gift(client, admin_h):
    response = await client.post(
        f"{API}/admin/campaigns",
        json=_milestone_campaign_payload(
            reward_type="physical_gift",
            reward_product_id=None,
        ),
        headers=admin_h,
    )

    assert response.status_code == 422, response.text


async def test_legacy_physical_gift_campaign_cannot_be_updated(
    client, db, admin_h
):
    campaign = await _create_discount_campaign(db)
    campaign.reward_type = RewardType.PHYSICAL_GIFT
    await db.commit()

    response = await client.patch(
        f"{API}/admin/campaigns/{campaign.id}",
        json={"name": "Attempted legacy edit"},
        headers=admin_h,
    )

    assert response.status_code == 409, response.text
    assert response.json()["detail"] == (
        "Legacy physical_gift campaigns are read-only; "
        "create a free_addon campaign instead."
    )

    await db.refresh(campaign)
    assert campaign.name == "Original campaign"
    assert campaign.reward_type == RewardType.PHYSICAL_GIFT


async def test_legacy_physical_gift_campaign_cannot_be_activated(
    client, db, admin_h
):
    campaign = await _create_discount_campaign(db)
    campaign.reward_type = RewardType.PHYSICAL_GIFT
    campaign.is_active = True
    await db.commit()

    response = await client.post(
        f"{API}/admin/campaigns/{campaign.id}/activate",
        headers=admin_h,
    )

    assert response.status_code == 409, response.text
    assert response.json()["detail"] == (
        "Legacy physical_gift campaigns cannot be activated; "
        "create a free_addon campaign instead."
    )

    await db.refresh(campaign)
    assert campaign.is_active is True
    assert campaign.reward_type == RewardType.PHYSICAL_GIFT
