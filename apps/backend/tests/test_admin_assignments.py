import pytest
from app.core.config import settings
from app.models.admin_assignment import AdminNotificationOutbox, OrderAssignment
from app.models.order import Order, OrderStatus
from app.models.payment import Payment, PaymentStatus
from app.models.public_activity import PublicActivityOutbox
from app.services.admin_assignments import assign_paid_order
from sqlalchemy import func, select

from tests.helpers import (
    API,
    claim,
    ingest,
    pending_review,
    place_order,
    register_customer,
)


@pytest.fixture(autouse=True)
async def _customer(client, bot_h):
    await register_customer(client, bot_h)


async def _assignment_for(db, order_number):
    order = await db.scalar(
        select(Order).where(Order.order_number == order_number)
    )
    assert order is not None
    return await db.scalar(
        select(OrderAssignment).where(OrderAssignment.order_id == order.id)
    )


async def test_paid_orders_rotate_through_four_admins(
    client, bot_h, device_h, catalog, db, monkeypatch
):
    monkeypatch.setattr(settings, "ADMIN_IDS", "9101,9102,9103,9104")

    expected = [9101, 9102, 9103, 9104, 9101]
    assigned = []

    for index, admin_id in enumerate(expected):
        order = await place_order(client, bot_h, catalog.p5.id)
        reference = f"ROTATE{index:05d}"

        claim_response = await claim(
            client, bot_h, order["order_number"], reference
        )
        assert claim_response.status_code == 201

        ingest_response = await ingest(
            client, device_h, reference, "5.00"
        )
        assert ingest_response.status_code == 200
        assert ingest_response.json()["status"] == "matched"

        assignment = await _assignment_for(db, order["order_number"])
        assert assignment is not None
        assigned.append(assignment.assigned_admin_telegram_id)

        outbox = await db.scalar(
            select(AdminNotificationOutbox).where(
                AdminNotificationOutbox.assignment_id == assignment.id
            )
        )
        assert outbox is not None
        assert outbox.assigned_admin_telegram_id == admin_id
        assert outbox.status == "pending"

    assert assigned == expected


async def test_assignment_is_idempotent(
    client, bot_h, device_h, catalog, db, monkeypatch
):
    order_data = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order_data["order_number"], "IDEMPOTENT1")
    response = await ingest(client, device_h, "IDEMPOTENT1", "5.00")
    assert response.status_code == 200

    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )
    assert order is not None

    original = await assign_paid_order(db, order)
    await db.commit()

    # An existing assignment must be returned without requiring fresh configuration.
    monkeypatch.setattr(settings, "ADMIN_IDS", "")
    repeated = await assign_paid_order(db, order)
    await db.commit()

    assert repeated.id == original.id

    assignment_count = await db.scalar(
        select(func.count()).select_from(OrderAssignment).where(
            OrderAssignment.order_id == order.id
        )
    )
    outbox_count = await db.scalar(
        select(func.count()).select_from(AdminNotificationOutbox).where(
            AdminNotificationOutbox.assignment_id == original.id
        )
    )

    public_activity_count = await db.scalar(
        select(func.count()).select_from(PublicActivityOutbox).where(
            PublicActivityOutbox.event_key == f"delivery_assigned:{original.id}"
        )
    )

    assert assignment_count == 1
    assert outbox_count == 1
    assert public_activity_count == 1


async def test_needs_review_payment_gets_no_assignment_or_outbox(
    client, bot_h, device_h, catalog, db, super_h
):
    order_data = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order_data["order_number"], "REVIEWONLY1")

    response = await ingest(client, device_h, "REVIEWONLY1", "4.00")
    assert response.status_code == 200
    assert response.json()["status"] == "review"

    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )
    payment = await db.scalar(
        select(Payment).where(Payment.order_id == order.id)
    )

    assert order.status == OrderStatus.PAYMENT_SUBMITTED
    assert payment.status == PaymentStatus.NEEDS_REVIEW

    assignment_count = await db.scalar(
        select(func.count()).select_from(OrderAssignment).where(
            OrderAssignment.order_id == order.id
        )
    )
    assert assignment_count == 0

    outbox_count = await db.scalar(
        select(func.count()).select_from(AdminNotificationOutbox)
    )
    assert outbox_count == 0


async def test_manual_approval_creates_assignment_and_outbox(
    client, bot_h, device_h, catalog, db, admin_h, super_h
):
    order_data = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order_data["order_number"], "MANUALASSIGN1")
    await ingest(client, device_h, "MANUALASSIGN1", "4.00")

    [payment] = await pending_review(client, super_h)

    response = await client.post(
        f"{API}/admin/payments/{payment['id']}/approve",
        json={"note": "Payment confirmed manually"},
        headers=admin_h,
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "verified"

    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )
    assert order.status == OrderStatus.PAID

    assignment = await db.scalar(
        select(OrderAssignment).where(OrderAssignment.order_id == order.id)
    )
    assert assignment is not None

    outbox = await db.scalar(
        select(AdminNotificationOutbox).where(
            AdminNotificationOutbox.assignment_id == assignment.id
        )
    )
    assert outbox is not None
    assert outbox.assigned_admin_telegram_id == assignment.assigned_admin_telegram_id
    assert outbox.status == "pending"


async def test_missing_admin_configuration_does_not_commit_paid_order(
    client, bot_h, device_h, catalog, db, monkeypatch
):
    order_data = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order_data["order_number"], "NOADMINCFG01")

    monkeypatch.setattr(settings, "ADMIN_IDS", "")

    response = await ingest(client, device_h, "NOADMINCFG01", "5.00")
    assert response.status_code == 503, response.text

    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )
    payment = await db.scalar(
        select(Payment).where(Payment.order_id == order.id)
    )

    # Evidence is committed independently, but failed assignment must roll
    # back the payment/order state changes.
    assert order.status == OrderStatus.PAYMENT_SUBMITTED
    assert payment.status == PaymentStatus.PENDING

    assignment_count = await db.scalar(
        select(func.count()).select_from(OrderAssignment).where(
            OrderAssignment.order_id == order.id
        )
    )
    assert assignment_count == 0

    outbox_count = await db.scalar(
        select(func.count()).select_from(AdminNotificationOutbox)
    )
    assert outbox_count == 0
