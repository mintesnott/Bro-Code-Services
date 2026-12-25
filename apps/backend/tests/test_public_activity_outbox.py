import uuid
from datetime import timedelta

from app.models.public_activity import PublicActivityOutbox
from app.services.orders import now_utc

from tests.helpers import API


async def _create_public_activity(db):
    item = PublicActivityOutbox(
        event_key=f"public-activity-test:{uuid.uuid4()}",
        event_type="customer_registered",
        payload={
            "event_type": "customer_registered",
            "occurred_at": now_utc().isoformat(),
        },
    )
    db.add(item)
    await db.commit()
    return item


async def _claim(client, bot_h):
    return await client.post(
        f"{API}/bot/public-activity/outbox/claim",
        headers=bot_h,
    )


async def test_public_activity_claim_returns_item_and_leases_it(
    client, db, bot_h
):
    outbox = await _create_public_activity(db)

    response = await _claim(client, bot_h)
    assert response.status_code == 200, response.text
    [item] = response.json()

    assert item["outbox_id"] == str(outbox.id)
    assert item["event_type"] == "customer_registered"
    assert item["payload"]["event_type"] == "customer_registered"
    assert item["attempts"] == 1
    assert item["lease_token"]

    second = await _claim(client, bot_h)
    assert second.status_code == 200
    assert second.json() == []

    await db.refresh(outbox)
    assert outbox.status == "pending"
    assert outbox.attempts == 1
    assert outbox.lease_token is not None
    assert outbox.locked_until is not None


async def test_public_activity_rejects_wrong_lease_token(
    client, db, bot_h
):
    outbox = await _create_public_activity(db)
    response = await _claim(client, bot_h)
    [_item] = response.json()

    ack = await client.post(
        f"{API}/bot/public-activity/outbox/{outbox.id}/sent",
        headers=bot_h,
        json={"lease_token": str(uuid.uuid4())},
    )
    assert ack.status_code == 409


async def test_public_activity_rejects_expired_lease(
    client, db, bot_h
):
    outbox = await _create_public_activity(db)
    response = await _claim(client, bot_h)
    [item] = response.json()

    await db.refresh(outbox)
    outbox.locked_until = now_utc() - timedelta(seconds=1)
    await db.commit()

    ack = await client.post(
        f"{API}/bot/public-activity/outbox/{item['outbox_id']}/sent",
        headers=bot_h,
        json={"lease_token": item["lease_token"]},
    )
    assert ack.status_code == 409


async def test_public_activity_acknowledges_sent(
    client, db, bot_h
):
    outbox = await _create_public_activity(db)
    response = await _claim(client, bot_h)
    [item] = response.json()

    ack = await client.post(
        f"{API}/bot/public-activity/outbox/{item['outbox_id']}/sent",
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


async def test_public_activity_transient_failure_retries_with_backoff(
    client, db, bot_h
):
    outbox = await _create_public_activity(db)
    response = await _claim(client, bot_h)
    [item] = response.json()

    failure = await client.post(
        f"{API}/bot/public-activity/outbox/{item['outbox_id']}/failed",
        headers=bot_h,
        json={
            "lease_token": item["lease_token"],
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

    retry = await _claim(client, bot_h)
    assert retry.status_code == 200
    [retried_item] = retry.json()
    assert retried_item["attempts"] == 2
    assert retried_item["lease_token"] != item["lease_token"]


async def test_public_activity_permanent_failure_stops_retries(
    client, db, bot_h
):
    outbox = await _create_public_activity(db)
    response = await _claim(client, bot_h)
    [item] = response.json()

    failure = await client.post(
        f"{API}/bot/public-activity/outbox/{item['outbox_id']}/failed",
        headers=bot_h,
        json={
            "lease_token": item["lease_token"],
            "error": "Telegram chat not found",
            "permanent": True,
        },
    )
    assert failure.status_code == 200
    assert failure.json() == {
        "status": "failed",
        "permanent": True,
    }

    await db.refresh(outbox)
    assert outbox.status == "failed"
    assert outbox.last_error == "Telegram chat not found"
    assert outbox.lease_token is None
    assert outbox.locked_until is None

    retry = await _claim(client, bot_h)
    assert retry.status_code == 200
    assert retry.json() == []
