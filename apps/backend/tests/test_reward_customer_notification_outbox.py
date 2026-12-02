import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.models import Customer, RewardCustomerNotificationOutbox
from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
    RewardType,
)
from app.services.orders import now_utc
from tests.helpers import API


async def _create_notification(db):
    now = datetime.now(UTC)
    customer = Customer(
        full_name="Reward Notification Customer",
        telegram_id=82003,
        telegram_username="reward_test",
    )
    campaign = RewardCampaign(
        name="Test Personal Gift",
        campaign_type=CampaignType.PERSONAL_GIFT,
        reward_type=RewardType.STORE_CREDIT,
        reward_value=Decimal("20.00"),
        reward_cost=Decimal("10.00"),
        currency="ETB",
        reward_quantity=1,
        max_claims=5,
        budget_limit=Decimal("100.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=7),
        is_active=True,
    )
    db.add_all([customer, campaign])
    await db.flush()

    claim = RewardClaim(
        campaign_id=campaign.id,
        customer_id=customer.id,
        status=RewardClaimStatus.FULFILLED,
        reserved_cost=Decimal("10.00"),
        actual_cost=Decimal("10.00"),
        claimed_at=now,
    )
    db.add(claim)
    await db.flush()

    outbox = RewardCustomerNotificationOutbox(
        claim_id=claim.id,
        event_type="personal_gift_assigned",
        recipient_telegram_id=customer.telegram_id,
        payload={
            "campaign_name": campaign.name,
            "reward_type": campaign.reward_type.value,
            "reward_value": str(campaign.reward_value),
            "currency": campaign.currency,
            "product_name": None,
        },
    )
    db.add(outbox)
    await db.commit()

    return customer, outbox


async def _claim(client, bot_h):
    return await client.post(
        f"{API}/bot/reward-customer-notifications/outbox/claim",
        headers=bot_h,
    )


async def test_reward_notification_claim_returns_snapshot(client, db, bot_h):
    customer, outbox = await _create_notification(db)

    response = await _claim(client, bot_h)

    assert response.status_code == 200, response.text
    [item] = response.json()

    assert item["outbox_id"] == str(outbox.id)
    assert item["recipient_telegram_id"] == customer.telegram_id
    assert item["event_type"] == "personal_gift_assigned"
    assert item["payload"] == outbox.payload
    assert item["attempts"] == 1
    assert item["lease_token"]

    await db.refresh(outbox)
    assert outbox.attempts == 1
    assert outbox.lease_token == uuid.UUID(item["lease_token"])
    assert outbox.locked_until is not None

    second = await _claim(client, bot_h)
    assert second.status_code == 200
    assert second.json() == []


async def test_reward_notification_rejects_wrong_lease_token(client, db, bot_h):
    _, outbox = await _create_notification(db)
    await _claim(client, bot_h)

    ack = await client.post(
        f"{API}/bot/reward-customer-notifications/outbox/{outbox.id}/sent",
        headers=bot_h,
        json={"lease_token": str(uuid.uuid4())},
    )

    assert ack.status_code == 409


async def test_reward_notification_rejects_expired_lease(client, db, bot_h):
    _, outbox = await _create_notification(db)
    response = await _claim(client, bot_h)
    [item] = response.json()

    await db.refresh(outbox)
    outbox.locked_until = now_utc() - timedelta(seconds=1)
    await db.commit()

    ack = await client.post(
        f"{API}/bot/reward-customer-notifications/outbox/{item['outbox_id']}/sent",
        headers=bot_h,
        json={"lease_token": item["lease_token"]},
    )

    assert ack.status_code == 409


async def test_reward_notification_sent_acknowledgement(client, db, bot_h):
    _, outbox = await _create_notification(db)
    response = await _claim(client, bot_h)
    [item] = response.json()

    ack = await client.post(
        f"{API}/bot/reward-customer-notifications/outbox/{item['outbox_id']}/sent",
        headers=bot_h,
        json={"lease_token": item["lease_token"]},
    )

    assert ack.status_code == 200
    assert ack.json() == {"status": "sent"}

    await db.refresh(outbox)
    assert outbox.status == "sent"
    assert outbox.sent_at is not None
    assert outbox.locked_until is None
    assert outbox.lease_token is None
    assert outbox.last_error is None


async def test_reward_notification_failure_retries_with_new_lease(
    client, db, bot_h
):
    _, outbox = await _create_notification(db)
    first_response = await _claim(client, bot_h)
    [first] = first_response.json()

    failure = await client.post(
        f"{API}/bot/reward-customer-notifications/outbox/{first['outbox_id']}/failed",
        headers=bot_h,
        json={
            "lease_token": first["lease_token"],
            "error": "Telegram temporarily unavailable",
        },
    )

    assert failure.status_code == 200
    assert failure.json() == {
        "status": "pending",
        "permanent": False,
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

    second_response = await _claim(client, bot_h)
    assert second_response.status_code == 200
    [second] = second_response.json()

    assert second["outbox_id"] == first["outbox_id"]
    assert second["attempts"] == 2
    assert second["lease_token"] != first["lease_token"]


async def test_reward_notification_permanent_failure_is_not_retried(
    client, db, bot_h
):
    _, outbox = await _create_notification(db)
    response = await _claim(client, bot_h)
    [item] = response.json()

    failure = await client.post(
        f"{API}/bot/reward-customer-notifications/outbox/{item['outbox_id']}/failed",
        headers=bot_h,
        json={
            "lease_token": item["lease_token"],
            "error": "Recipient blocked the bot",
            "permanent": True,
        },
    )

    assert failure.status_code == 200
    assert failure.json() == {"status": "failed", "permanent": True}

    await db.refresh(outbox)
    assert outbox.status == "failed"
    assert outbox.last_error == "Recipient blocked the bot"
    assert outbox.lease_token is None
    assert outbox.locked_until is None

    retry = await _claim(client, bot_h)
    assert retry.status_code == 200
    assert retry.json() == []


async def test_reward_notification_outbox_requires_bot_key(client):
    response = await client.post(
        f"{API}/bot/reward-customer-notifications/outbox/claim"
    )
    assert response.status_code == 401
