import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardCampaignEventOutbox,
    RewardType,
)
from app.services.orders import now_utc

from tests.helpers import API


async def _create_campaign_event(db):
    now = datetime.now(UTC)
    campaign = RewardCampaign(
        name=f"Campaign Event Test {uuid.uuid4().hex[:8]}",
        campaign_type=CampaignType.PERSONAL_GIFT,
        reward_type=RewardType.PHYSICAL_GIFT,
        reward_value=Decimal("0.00"),
        reward_cost=Decimal("10.00"),
        currency="ETB",
        reward_quantity=1,
        max_claims=10,
        max_winners=2,
        budget_limit=Decimal("100.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=7),
        is_active=False,
    )
    db.add(campaign)
    await db.flush()

    outbox = RewardCampaignEventOutbox(
        campaign_id=campaign.id,
        event_type="REWARDS_EXHAUSTED",
        status="pending",
    )
    db.add(outbox)
    await db.commit()
    return campaign, outbox


async def _claim(client, bot_h):
    return await client.post(
        f"{API}/bot/admin/campaign-events/outbox/claim",
        headers=bot_h,
    )


async def test_campaign_event_claim_returns_snapshot_and_prevents_duplicate(
    client, db, bot_h
):
    campaign, outbox = await _create_campaign_event(db)

    response = await _claim(client, bot_h)
    assert response.status_code == 200, response.text
    [item] = response.json()

    assert item["outbox_id"] == str(outbox.id)
    assert item["event_type"] == "REWARDS_EXHAUSTED"
    assert item["campaign"] == {
        "id": str(campaign.id),
        "name": campaign.name,
        "campaign_type": "personal_gift",
        "max_winners": 2,
    }
    assert item["attempts"] == 1
    assert item["lease_token"]

    second = await _claim(client, bot_h)
    assert second.status_code == 200
    assert second.json() == []

    await db.refresh(outbox)
    assert outbox.status == "pending"
    assert outbox.attempts == 1


async def test_campaign_event_outbox_rejects_wrong_lease(
    client, db, bot_h
):
    _, outbox = await _create_campaign_event(db)
    await _claim(client, bot_h)

    ack = await client.post(
        f"{API}/bot/admin/campaign-events/outbox/{outbox.id}/sent",
        headers=bot_h,
        json={"lease_token": str(uuid.uuid4())},
    )
    assert ack.status_code == 409


async def test_campaign_event_outbox_rejects_expired_lease(
    client, db, bot_h
):
    _, outbox = await _create_campaign_event(db)
    response = await _claim(client, bot_h)
    [item] = response.json()

    await db.refresh(outbox)
    outbox.locked_until = now_utc() - timedelta(seconds=1)
    await db.commit()

    ack = await client.post(
        f"{API}/bot/admin/campaign-events/outbox/{item['outbox_id']}/sent",
        headers=bot_h,
        json={"lease_token": item["lease_token"]},
    )
    assert ack.status_code == 409


async def test_campaign_event_outbox_acknowledges_sent(
    client, db, bot_h
):
    _, outbox = await _create_campaign_event(db)
    response = await _claim(client, bot_h)
    [item] = response.json()

    ack = await client.post(
        f"{API}/bot/admin/campaign-events/outbox/{item['outbox_id']}/sent",
        headers=bot_h,
        json={"lease_token": item["lease_token"]},
    )
    assert ack.status_code == 200
    assert ack.json()["status"] == "sent"

    await db.refresh(outbox)
    assert outbox.status == "sent"
    assert outbox.sent_at is not None
    assert outbox.locked_until is None
    assert outbox.lease_token is None
    assert outbox.last_error is None


async def test_campaign_event_outbox_failure_retries_with_backoff(
    client, db, bot_h
):
    _, outbox = await _create_campaign_event(db)
    response = await _claim(client, bot_h)
    [item] = response.json()

    failure = await client.post(
        f"{API}/bot/admin/campaign-events/outbox/{item['outbox_id']}/failed",
        headers=bot_h,
        json={
            "lease_token": item["lease_token"],
            "error": "Telegram temporarily unavailable",
        },
    )
    assert failure.status_code == 200
    assert failure.json() == {
        "status": "pending",
        "retry_after_seconds": 30,
    }

    await db.refresh(outbox)
    assert outbox.status == "pending"
    assert outbox.attempts == 1
    assert outbox.last_error == "Telegram temporarily unavailable"
    assert outbox.next_attempt_at > now_utc()
    assert outbox.lease_token is None
    assert outbox.locked_until is None

    outbox.next_attempt_at = now_utc() - timedelta(seconds=1)
    await db.commit()

    retry = await _claim(client, bot_h)
    assert retry.status_code == 200
    [retried_item] = retry.json()
    assert retried_item["attempts"] == 2
    assert retried_item["lease_token"] != item["lease_token"]
