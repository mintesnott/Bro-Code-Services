from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.models.rewards import CampaignType, RewardCampaign, RewardType
from app.services.rewards import expire_campaigns

NOW = datetime(2030, 1, 10, 12, 0, tzinfo=UTC)


async def _create_campaign(
    db,
    *,
    campaign_type=CampaignType.DISCOUNT,
    ends_at=NOW - timedelta(seconds=1),
    is_active=True,
):
    campaign = RewardCampaign(
        name=f"Expiry test {campaign_type.value}",
        campaign_type=campaign_type,
        reward_type=(
            RewardType.DRAW_ENTRY
            if campaign_type == CampaignType.LUCKY_DRAW
            else RewardType.FIXED_AMOUNT
        ),
        reward_value=Decimal("5.00"),
        reward_cost=Decimal("5.00"),
        currency="ETB",
        minimum_paid_orders=0,
        referrals_required=1,
        max_winners=1 if campaign_type == CampaignType.LUCKY_DRAW else None,
        budget_limit=Decimal("100.00"),
        reserved_budget=Decimal("10.00"),
        spent_budget=Decimal("20.00"),
        starts_at=NOW - timedelta(days=2),
        ends_at=ends_at,
        is_active=is_active,
    )
    db.add(campaign)
    await db.flush()
    return campaign


async def test_expire_campaigns_deactivates_campaign_at_end_boundary(db):
    campaign = await _create_campaign(db, ends_at=NOW)

    count = await expire_campaigns(db, now=NOW)

    assert count == 1
    assert campaign.is_active is False
    assert campaign.reserved_budget == Decimal("10.00")
    assert campaign.spent_budget == Decimal("20.00")


async def test_expire_campaigns_leaves_campaign_ending_in_future_active(db):
    campaign = await _create_campaign(db, ends_at=NOW + timedelta(microseconds=1))

    count = await expire_campaigns(db, now=NOW)

    assert count == 0
    assert campaign.is_active is True


async def test_expire_campaigns_skips_inactive_and_no_end_date_campaigns(db):
    inactive = await _create_campaign(db, is_active=False)
    no_end = await _create_campaign(db, ends_at=None)

    count = await expire_campaigns(db, now=NOW)

    assert count == 0
    assert inactive.is_active is False
    assert no_end.is_active is True


async def test_expire_campaigns_excludes_lucky_draw(db):
    campaign = await _create_campaign(
        db,
        campaign_type=CampaignType.LUCKY_DRAW,
    )

    count = await expire_campaigns(db, now=NOW)

    assert count == 0
    assert campaign.is_active is True


async def test_expire_campaigns_is_idempotent(db):
    campaign = await _create_campaign(db)

    first_count = await expire_campaigns(db, now=NOW)
    second_count = await expire_campaigns(db, now=NOW)

    assert first_count == 1
    assert second_count == 0
    assert campaign.is_active is False


async def test_expire_campaigns_respects_batch_limit_and_catches_up(db):
    campaigns = [
        await _create_campaign(db)
        for _ in range(3)
    ]

    first_count = await expire_campaigns(db, now=NOW, limit=2)
    await db.commit()

    second_count = await expire_campaigns(db, now=NOW, limit=2)

    assert first_count == 2
    assert second_count == 1
    assert all(campaign.is_active is False for campaign in campaigns)


async def test_expire_campaigns_skips_campaign_locked_by_another_worker(
    db,
    session_factory,
):
    campaign = await _create_campaign(db)
    await db.commit()

    first_count = await expire_campaigns(db, now=NOW)

    async with session_factory() as other_db:
        second_count = await expire_campaigns(other_db, now=NOW)

    assert first_count == 1
    assert second_count == 0

    await db.commit()

    async with session_factory() as verification_db:
        persisted = await verification_db.get(RewardCampaign, campaign.id)
        assert persisted is not None
        assert persisted.is_active is False


async def test_expire_campaigns_changes_roll_back_with_caller_transaction(
    db,
    session_factory,
):
    campaign = await _create_campaign(db)
    campaign_id = campaign.id
    await db.commit()

    await expire_campaigns(db, now=NOW)
    await db.rollback()

    async with session_factory() as verification_db:
        persisted = await verification_db.get(RewardCampaign, campaign_id)
        assert persisted is not None
        assert persisted.is_active is True


@pytest.mark.parametrize(
    "invalid_now",
    [
        datetime(2030, 1, 10, 12, 0),
        datetime(2030, 1, 10, 12, 0, tzinfo=UTC).replace(tzinfo=None),
    ],
)
async def test_expire_campaigns_rejects_naive_timestamp(db, invalid_now):
    with pytest.raises(ValueError, match="timezone-aware"):
        await expire_campaigns(db, now=invalid_now)


@pytest.mark.parametrize("invalid_limit", [0, -1, True, 1.5, "10"])
async def test_expire_campaigns_rejects_invalid_limit(db, invalid_limit):
    with pytest.raises(ValueError, match="positive integer"):
        await expire_campaigns(db, now=NOW, limit=invalid_limit)
