from decimal import Decimal

import pytest
from app.models.public_activity import PublicActivityOutbox
from app.services.public_activity import enqueue_public_activity
from sqlalchemy import select


async def test_order_announcement_masks_order_number_and_keeps_allowed_fields(db):
    await enqueue_public_activity(
        db,
        "order-created:test-1",
        "order_created",
        order_number="ORD-20261224-1234",
        product_names=["5 Birr Daily", "10 Birr Daily"],
        amount=Decimal("15.00"),
        currency="ETB",
    )

    item = await db.scalar(
        select(PublicActivityOutbox).where(
            PublicActivityOutbox.event_key == "order-created:test-1"
        )
    )

    assert item is not None
    assert item.event_type == "order_created"
    assert item.payload["order_number"] == "ORD***34"
    assert item.payload["product_names"] == ["5 Birr Daily", "10 Birr Daily"]
    assert item.payload["amount"] == "15.00"
    assert item.payload["currency"] == "ETB"
    assert item.payload["event_type"] == "order_created"
    assert item.payload["occurred_at"]


async def test_deposit_announcement_drops_order_and_product_fields(db):
    await enqueue_public_activity(
        db,
        "deposit-submitted:test-1",
        "deposit_submitted",
        order_number="ORD-20261224-1234",
        product_names=["Private product"],
        amount=Decimal(50),
        currency="etb",
    )

    item = await db.scalar(
        select(PublicActivityOutbox).where(
            PublicActivityOutbox.event_key == "deposit-submitted:test-1"
        )
    )

    assert item is not None
    assert item.payload["amount"] == "50"
    assert item.payload["currency"] == "ETB"
    assert "order_number" not in item.payload
    assert "product_names" not in item.payload


async def test_duplicate_event_key_creates_only_one_announcement(db):
    for _ in range(2):
        await enqueue_public_activity(
            db,
            "customer-registered:test-1",
            "customer_registered",
        )

    items = (
        await db.scalars(
            select(PublicActivityOutbox).where(
                PublicActivityOutbox.event_key == "customer-registered:test-1"
            )
        )
    ).all()

    assert len(items) == 1


async def test_unsupported_event_type_is_rejected(db):
    with pytest.raises(ValueError, match="Unsupported public activity event"):
        await enqueue_public_activity(
            db,
            "unsupported:test-1",
            "customer_blocked",
        )


async def test_non_finite_amount_is_rejected(db):
    with pytest.raises(ValueError, match="must be finite"):
        await enqueue_public_activity(
            db,
            "deposit-submitted:test-2",
            "deposit_submitted",
            amount=Decimal("NaN"),
            currency="ETB",
        )
