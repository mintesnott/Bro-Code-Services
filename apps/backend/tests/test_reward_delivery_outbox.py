import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.models import Customer
from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
    RewardDelivery,
    RewardDeliveryOutbox,
    RewardType,
)
from app.services.orders import now_utc

from tests.helpers import API


async def _create_delivery(db, product):
    now = datetime.now(UTC)
    customer = Customer(
        full_name="Delivery Test Customer",
        telegram_id=82002,
        telegram_username="delivery_test",
    )
    campaign = RewardCampaign(
        name=f"Delivery Test {uuid.uuid4().hex[:8]}",
        campaign_type=CampaignType.PERSONAL_GIFT,
        reward_type=RewardType.FREE_ADDON,
        reward_value=Decimal("0.00"),
        reward_cost=Decimal("10.00"),
        currency="ETB",
        reward_product_id=product.id,
        reward_quantity=2,
        max_claims=5,
        budget_limit=Decimal("100.00"),
        reserved_budget=Decimal("10.00"),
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
        status=RewardClaimStatus.AWARDED,
        reserved_cost=Decimal("10.00"),
        actual_cost=Decimal("0.00"),
        claimed_at=now,
    )
    db.add(claim)
    await db.flush()

    delivery = RewardDelivery(
        claim_id=claim.id,
        product_id=product.id,
        product_name_snapshot=product.name,
        product_details_snapshot=product.details or {},
        product_input_fields_snapshot=product.input_fields or [],
        quantity=2,
        customer_snapshot={
            "customer_id": str(customer.id),
            "full_name": customer.full_name,
            "telegram_id": customer.telegram_id,
            "telegram_username": customer.telegram_username,
        },
        status="pending",
    )
    outbox = RewardDeliveryOutbox(claim_id=claim.id, status="pending")
    db.add_all([delivery, outbox])
    await db.commit()
    return customer, campaign, claim, delivery, outbox


async def _claim(client, bot_h):
    return await client.post(
        f"{API}/bot/admin/reward-deliveries/outbox/claim",
        headers=bot_h,
    )


async def test_reward_delivery_claim_returns_snapshot_and_prevents_duplicate(
    client, db, bot_h, catalog
):
    customer, campaign, claim, delivery, outbox = await _create_delivery(
        db, catalog.p5
    )

    response = await _claim(client, bot_h)
    assert response.status_code == 200, response.text
    [item] = response.json()

    assert item["outbox_id"] == str(outbox.id)
    assert item["claim_id"] == str(claim.id)
    assert item["campaign"]["id"] == str(campaign.id)
    assert item["delivery"]["product_name"] == catalog.p5.name
    assert item["delivery"]["quantity"] == 2
    assert item["delivery"]["customer"]["telegram_id"] == customer.telegram_id
    assert item["attempts"] == 1
    assert item["lease_token"]

    second = await _claim(client, bot_h)
    assert second.status_code == 200
    assert second.json() == []

    await db.refresh(delivery)
    await db.refresh(claim)
    assert delivery.status == "pending"
    assert claim.status == RewardClaimStatus.AWARDED


async def test_reward_delivery_outbox_rejects_wrong_lease(
    client, db, bot_h, catalog
):
    _, _, _, _, outbox = await _create_delivery(db, catalog.p5)
    await _claim(client, bot_h)

    ack = await client.post(
        f"{API}/bot/admin/reward-deliveries/outbox/{outbox.id}/sent",
        headers=bot_h,
        json={"lease_token": str(uuid.uuid4())},
    )
    assert ack.status_code == 409


async def test_reward_delivery_outbox_rejects_expired_lease(
    client, db, bot_h, catalog
):
    _, _, _, _, outbox = await _create_delivery(db, catalog.p5)
    response = await _claim(client, bot_h)
    [item] = response.json()

    await db.refresh(outbox)
    outbox.locked_until = now_utc() - timedelta(seconds=1)
    await db.commit()

    ack = await client.post(
        f"{API}/bot/admin/reward-deliveries/outbox/{item['outbox_id']}/sent",
        headers=bot_h,
        json={"lease_token": item["lease_token"]},
    )
    assert ack.status_code == 409


async def test_reward_delivery_outbox_acknowledges_sent(
    client, db, bot_h, catalog
):
    _, _, _, _, outbox = await _create_delivery(db, catalog.p5)
    response = await _claim(client, bot_h)
    [item] = response.json()

    ack = await client.post(
        f"{API}/bot/admin/reward-deliveries/outbox/{item['outbox_id']}/sent",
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


async def test_reward_delivery_outbox_failure_retries_with_backoff(
    client, db, bot_h, catalog
):
    _, _, _, _, outbox = await _create_delivery(db, catalog.p5)
    response = await _claim(client, bot_h)
    [item] = response.json()

    failure = await client.post(
        f"{API}/bot/admin/reward-deliveries/outbox/{item['outbox_id']}/failed",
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
