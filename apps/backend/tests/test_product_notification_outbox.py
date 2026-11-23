from datetime import timedelta
import uuid

from sqlalchemy import select

from app.models import (
    Customer,
    ProductNotificationEvent,
    ProductNotificationOutbox,
)
from app.services.orders import now_utc
from tests.helpers import API


async def _create_notification(db, product):
    customer = Customer(
        full_name="Notification Customer",
        telegram_id=82001,
    )
    event = ProductNotificationEvent(
        product_id=product.id,
        event_type="new_product",
        product_snapshot={
            "product_id": str(product.id),
            "name": "Test Product",
            "description": "Test description",
            "price": "25.00",
            "currency": "ETB",
            "available_quantity": 8,
            "details": {"data": "2GB"},
        },
    )

    db.add_all([customer, event])
    await db.flush()

    outbox = ProductNotificationOutbox(
        event_id=event.id,
        customer_id=customer.id,
    )
    db.add(outbox)
    await db.commit()

    return customer, event, outbox


async def _claim(client, bot_h):
    return await client.post(
        f"{API}/bot/product-notifications/outbox/claim",
        headers=bot_h,
    )


async def test_product_notification_claim_returns_customer_and_snapshot(
    client, db, bot_h, catalog
):
    customer, event, outbox = await _create_notification(db, catalog.p5)

    response = await _claim(client, bot_h)

    assert response.status_code == 200, response.text
    [item] = response.json()

    assert item["outbox_id"] == str(outbox.id)
    assert item["customer_telegram_id"] == customer.telegram_id
    assert item["event_type"] == "new_product"
    assert item["product"]["name"] == "Test Product"
    assert item["product"]["available_quantity"] == 8
    assert item["attempts"] == 1
    assert item["lease_token"]

    await db.refresh(outbox)
    assert outbox.attempts == 1
    assert outbox.lease_token == uuid.UUID(item["lease_token"])
    assert outbox.locked_until is not None

    # An active lease must prevent a duplicate claim.
    second = await _claim(client, bot_h)
    assert second.status_code == 200
    assert second.json() == []


async def test_product_notification_rejects_wrong_lease_token(
    client, db, bot_h, catalog
):
    _, _, outbox = await _create_notification(db, catalog.p5)

    response = await _claim(client, bot_h)
    [item] = response.json()

    ack = await client.post(
        f"{API}/bot/product-notifications/outbox/{outbox.id}/sent",
        headers=bot_h,
        json={"lease_token": str(uuid.uuid4())},
    )

    assert ack.status_code == 409


async def test_product_notification_rejects_expired_lease(
    client, db, bot_h, catalog
):
    _, _, outbox = await _create_notification(db, catalog.p5)

    response = await _claim(client, bot_h)
    [item] = response.json()

    await db.refresh(outbox)
    outbox.locked_until = now_utc() - timedelta(seconds=1)
    await db.commit()

    ack = await client.post(
        f"{API}/bot/product-notifications/outbox/{item['outbox_id']}/sent",
        headers=bot_h,
        json={"lease_token": item["lease_token"]},
    )

    assert ack.status_code == 409


async def test_product_notification_sent_acknowledgement(
    client, db, bot_h, catalog
):
    _, _, outbox = await _create_notification(db, catalog.p5)

    response = await _claim(client, bot_h)
    [item] = response.json()

    ack = await client.post(
        f"{API}/bot/product-notifications/outbox/{item['outbox_id']}/sent",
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


async def test_product_notification_failure_retries_with_new_lease(
    client, db, bot_h, catalog
):
    _, _, outbox = await _create_notification(db, catalog.p5)

    first_response = await _claim(client, bot_h)
    [first] = first_response.json()

    failure = await client.post(
        f"{API}/bot/product-notifications/outbox/{first['outbox_id']}/failed",
        headers=bot_h,
        json={
            "lease_token": first["lease_token"],
            "error": "Telegram temporarily unavailable",
        },
    )

    assert failure.status_code == 200
    assert failure.json()["status"] == "pending"
    assert failure.json()["retry_after_seconds"] == 30
    assert failure.json()["permanent"] is False

    await db.refresh(outbox)
    assert outbox.status == "pending"
    assert outbox.attempts == 1
    assert outbox.last_error == "Telegram temporarily unavailable"
    assert outbox.next_attempt_at > now_utc()
    assert outbox.lease_token is None
    assert outbox.locked_until is None

    # Make the retry due without waiting 30 seconds.
    outbox.next_attempt_at = now_utc() - timedelta(seconds=1)
    await db.commit()

    second_response = await _claim(client, bot_h)
    assert second_response.status_code == 200
    [second] = second_response.json()

    assert second["outbox_id"] == first["outbox_id"]
    assert second["attempts"] == 2
    assert second["lease_token"] != first["lease_token"]


async def test_product_notification_permanent_failure_is_not_retried(
    client, db, bot_h, catalog
):
    _, _, outbox = await _create_notification(db, catalog.p5)

    response = await _claim(client, bot_h)
    [item] = response.json()

    failure = await client.post(
        f"{API}/bot/product-notifications/outbox/{item['outbox_id']}/failed",
        headers=bot_h,
        json={
            "lease_token": item["lease_token"],
            "error": "Customer blocked the bot",
            "permanent": True,
        },
    )

    assert failure.status_code == 200
    assert failure.json() == {"status": "failed", "permanent": True}

    await db.refresh(outbox)
    assert outbox.status == "failed"
    assert outbox.last_error == "Customer blocked the bot"
    assert outbox.lease_token is None
    assert outbox.locked_until is None

    retry = await _claim(client, bot_h)
    assert retry.status_code == 200
    assert retry.json() == []


async def test_product_notification_outbox_requires_bot_key(client):
    response = await client.post(
        f"{API}/bot/product-notifications/outbox/claim"
    )
    assert response.status_code == 401
