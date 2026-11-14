from datetime import timedelta
import uuid

import pytest
from sqlalchemy import select

from app.models import AdminNotificationOutbox, Order, OrderAssignment, Payment
from app.services.orders import now_utc
from tests.helpers import (
    API,
    claim,
    get_order,
    ingest,
    place_order,
    register_customer,
)


def _admin_params(admin_id=9001):
    return {"admin_telegram_id": admin_id}


async def _paid_order(client, bot_h, device_h, catalog, reference):
    await register_customer(client, bot_h)
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], reference)
    await ingest(client, device_h, reference, "5.00")

    detail = await get_order(client, bot_h, order["order_number"])
    assert detail["status"] == "paid"
    return order["order_number"]


async def _review_order(client, bot_h, device_h, catalog, reference):
    await register_customer(client, bot_h)
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], reference)

    # Expected amount is 5 ETB; independent bank evidence reports 6 ETB.
    await ingest(client, device_h, reference, "6.00")

    detail = await get_order(client, bot_h, order["order_number"])
    assert detail["status"] == "payment_submitted"

    return order["order_number"]


async def _claim_outbox(client, bot_h):
    return await client.post(
        f"{API}/bot/admin/outbox/claim",
        headers=bot_h,
    )


async def test_outbox_claim_returns_assigned_admin_and_order_detail(
    client, bot_h, device_h, catalog, db
):
    number = await _paid_order(
        client, bot_h, device_h, catalog, "OUTBOX000001"
    )

    response = await _claim_outbox(client, bot_h)

    assert response.status_code == 200, response.text
    [item] = response.json()

    assert item["assigned_admin_telegram_id"] == 9001
    assert item["attempts"] == 1
    assert item["order"]["order_number"] == number
    assert item["order"]["status"] == "paid"
    assert item["lease_token"]

    outbox = await db.scalar(
        select(AdminNotificationOutbox).where(
            AdminNotificationOutbox.id == uuid.UUID(item["outbox_id"])
        )
    )
    assert outbox is not None
    assert outbox.attempts == 1
    assert outbox.lease_token == uuid.UUID(item["lease_token"])
    assert outbox.locked_until is not None

    # A currently leased notification must not be claimed again.
    second = await _claim_outbox(client, bot_h)
    assert second.status_code == 200
    assert second.json() == []


async def test_outbox_rejects_wrong_lease_token(
    client, bot_h, device_h, catalog
):
    await _paid_order(
        client, bot_h, device_h, catalog, "OUTBOX000002"
    )

    response = await _claim_outbox(client, bot_h)
    [item] = response.json()

    ack = await client.post(
        f"{API}/bot/admin/outbox/{item['outbox_id']}/sent",
        headers=bot_h,
        json={"lease_token": str(uuid.uuid4())},
    )

    assert ack.status_code == 409


async def test_outbox_rejects_expired_lease(
    client, bot_h, device_h, catalog, db
):
    await _paid_order(
        client, bot_h, device_h, catalog, "OUTBOX000003"
    )

    response = await _claim_outbox(client, bot_h)
    [item] = response.json()

    outbox = await db.get(
        AdminNotificationOutbox,
        uuid.UUID(item["outbox_id"]),
    )
    outbox.locked_until = now_utc() - timedelta(seconds=1)
    await db.commit()

    ack = await client.post(
        f"{API}/bot/admin/outbox/{item['outbox_id']}/sent",
        headers=bot_h,
        json={"lease_token": item["lease_token"]},
    )

    assert ack.status_code == 409


async def test_outbox_sent_acknowledgement_marks_notification_sent(
    client, bot_h, device_h, catalog, db
):
    await _paid_order(
        client, bot_h, device_h, catalog, "OUTBOX000004"
    )

    response = await _claim_outbox(client, bot_h)
    [item] = response.json()

    ack = await client.post(
        f"{API}/bot/admin/outbox/{item['outbox_id']}/sent",
        headers=bot_h,
        json={"lease_token": item["lease_token"]},
    )

    assert ack.status_code == 200
    assert ack.json()["status"] == "sent"

    outbox = await db.get(
        AdminNotificationOutbox,
        uuid.UUID(item["outbox_id"]),
    )
    await db.refresh(outbox)

    assert outbox.status == "sent"
    assert outbox.sent_at is not None
    assert outbox.locked_until is None
    assert outbox.lease_token is None
    assert outbox.last_error is None


async def test_failed_outbox_delivery_retries_same_admin(
    client, bot_h, device_h, catalog, db
):
    number = await _paid_order(
        client, bot_h, device_h, catalog, "OUTBOX000005"
    )

    first_response = await _claim_outbox(client, bot_h)
    [first] = first_response.json()

    failure = await client.post(
        f"{API}/bot/admin/outbox/{first['outbox_id']}/failed",
        headers=bot_h,
        json={
            "lease_token": first["lease_token"],
            "error": "Telegram temporarily unavailable",
        },
    )

    assert failure.status_code == 200
    assert failure.json()["status"] == "pending"
    assert failure.json()["assigned_admin_telegram_id"] == 9001
    assert failure.json()["retry_after_seconds"] == 30

    outbox = await db.get(
        AdminNotificationOutbox,
        uuid.UUID(first["outbox_id"]),
    )
    await db.refresh(outbox)

    assert outbox.status == "pending"
    assert outbox.attempts == 1
    assert outbox.assigned_admin_telegram_id == 9001
    assert outbox.last_error == "Telegram temporarily unavailable"
    assert outbox.next_attempt_at > now_utc()
    assert outbox.lease_token is None
    assert outbox.locked_until is None

    # Make the retry due without waiting 30 seconds.
    outbox.next_attempt_at = now_utc() - timedelta(seconds=1)
    await db.commit()

    second_response = await _claim_outbox(client, bot_h)
    assert second_response.status_code == 200
    [second] = second_response.json()

    assert second["outbox_id"] == first["outbox_id"]
    assert second["assigned_admin_telegram_id"] == 9001
    assert second["attempts"] == 2
    assert second["order"]["order_number"] == number
    assert second["lease_token"] != first["lease_token"]


async def test_review_order_is_visible_to_any_configured_admin(
    client, bot_h, device_h, catalog
):
    number = await _review_order(
        client, bot_h, device_h, catalog, "REVIEW000001"
    )

    response = await client.get(
        f"{API}/bot/admin/review-orders/{number}",
        headers=bot_h,
        params=_admin_params(9002),
    )

    assert response.status_code == 200, response.text
    detail = response.json()
    assert detail["order_number"] == number
    assert detail["payments"][-1]["status"] == "needs_review"


async def test_review_order_hides_orders_not_awaiting_review(
    client, bot_h, device_h, catalog
):
    number = await _paid_order(
        client, bot_h, device_h, catalog, "REVIEW000002"
    )

    response = await client.get(
        f"{API}/bot/admin/review-orders/{number}",
        headers=bot_h,
        params=_admin_params(9002),
    )

    assert response.status_code == 404


async def test_review_order_rejects_unconfigured_admin(
    client, bot_h, device_h, catalog
):
    number = await _review_order(
        client, bot_h, device_h, catalog, "REVIEW000003"
    )

    response = await client.get(
        f"{API}/bot/admin/review-orders/{number}",
        headers=bot_h,
        params=_admin_params(777777),
    )

    assert response.status_code == 403


async def test_outbox_endpoints_still_require_bot_key(client):
    response = await client.post("/api/v1/bot/admin/outbox/claim")
    assert response.status_code == 401
