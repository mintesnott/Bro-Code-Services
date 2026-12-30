from sqlalchemy import func, select

from app.models import (
    Customer,
    ProductNotificationEvent,
    ProductNotificationOutbox,
)
from app.models.catalog import Category
from tests.helpers import API, place_order


async def _add_customers(db):
    opted_in = Customer(
        full_name="Opted In",
        telegram_id=1001,
        new_product_notifications_enabled=True,
    )
    opted_out = Customer(
        full_name="Opted Out",
        telegram_id=71002,
        new_product_notifications_enabled=False,
    )
    blocked = Customer(
        full_name="Blocked",
        telegram_id=71003,
        new_product_notifications_enabled=True,
        is_blocked=True,
    )
    db.add_all([opted_in, opted_out, blocked])
    await db.commit()
    return opted_in, opted_out, blocked


async def _event_count(db, event_type=None):
    query = select(func.count()).select_from(ProductNotificationEvent)
    if event_type:
        query = query.where(ProductNotificationEvent.event_type == event_type)
    return await db.scalar(query)


async def _outbox_count(db):
    return await db.scalar(
        select(func.count()).select_from(ProductNotificationOutbox)
    )


async def test_new_product_event_queues_for_all_eligible_customers(
    client, db, super_h, catalog
):
    opted_in, opted_out, blocked = await _add_customers(db)

    response = await client.post(
        f"{API}/admin/products",
        headers=super_h,
        json={
            "category_id": str(catalog.child.id),
            "name": "New Test Product",
            "price": "25.00",
            "cost_price": "4.00",
            "currency": "ETB",
            "stock_quantity": 8,
            "details": {"data": "2GB"},
        },
    )

    assert response.status_code == 201, response.text

    event = await db.scalar(
        select(ProductNotificationEvent).where(
            ProductNotificationEvent.product_id == response.json()["id"]
        )
    )
    assert event is not None
    assert event.event_type == "new_product"
    assert event.product_snapshot["name"] == "New Test Product"
    assert event.product_snapshot["available_quantity"] == 8
    assert event.product_snapshot["price"] == "25.00"

    queued_customer_ids = set(
        (
            await db.scalars(
                select(ProductNotificationOutbox.customer_id).where(
                    ProductNotificationOutbox.event_id == event.id
                )
            )
        ).all()
    )

    assert queued_customer_ids == {opted_in.id, opted_out.id}
    assert blocked.id not in queued_customer_ids
    assert await _event_count(db) == 1
    assert await _outbox_count(db) == 2


async def test_new_product_without_available_stock_does_not_create_event(
    client, db, super_h, catalog
):
    await _add_customers(db)

    zero_stock = await client.post(
        f"{API}/admin/products",
        headers=super_h,
        json={
            "category_id": str(catalog.child.id),
            "name": "Zero Stock Product",
            "price": "10.00",
            "cost_price": "4.00",
            "stock_quantity": 0,
        },
    )
    assert zero_stock.status_code == 201, zero_stock.text

    inactive = await client.post(
        f"{API}/admin/products",
        headers=super_h,
        json={
            "category_id": str(catalog.child.id),
            "name": "Inactive Product",
            "price": "10.00",
            "cost_price": "4.00",
            "stock_quantity": 5,
            "is_active": False,
        },
    )
    assert inactive.status_code == 201, inactive.text

    assert await _event_count(db) == 0
    assert await _outbox_count(db) == 0


async def test_back_in_stock_event_only_on_zero_to_positive_transition(
    client, db, super_h, catalog
):
    await _add_customers(db)

    # Empty the product first. This is not itself a notification event.
    response = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        headers=super_h,
        json={"stock_quantity": 0},
    )
    assert response.status_code == 200, response.text
    assert await _event_count(db) == 0

    # Zero -> positive must create one event.
    response = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        headers=super_h,
        json={"stock_quantity": 5},
    )
    assert response.status_code == 200, response.text
    assert await _event_count(db, "back_in_stock") == 1

    event = await db.scalar(
        select(ProductNotificationEvent).where(
            ProductNotificationEvent.event_type == "back_in_stock"
        )
    )
    assert event.product_snapshot["available_quantity"] == 5

    # Positive -> positive must not create another event.
    response = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        headers=super_h,
        json={"stock_quantity": 12},
    )
    assert response.status_code == 200, response.text

    # Name and price edits must not create events either.
    response = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        headers=super_h,
        json={"name": "Renamed Product", "price": "8.00", "cost_price": "5.00"},
    )
    assert response.status_code == 200, response.text

    assert await _event_count(db) == 1
    assert await _event_count(db, "back_in_stock") == 1
    assert await _outbox_count(db) == 2


async def test_reservation_release_creates_back_in_stock_event(
    client, db, bot_h, super_h, catalog
):
    await _add_customers(db)

    # Set stock to one, then reserve that one unit through a real order.
    response = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        headers=super_h,
        json={"stock_quantity": 1},
    )
    assert response.status_code == 200, response.text

    order = await place_order(client, bot_h, catalog.p5.id)

    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 1
    assert catalog.p5.reserved_quantity == 1
    assert catalog.p5.available_quantity == 0
    assert await _event_count(db) == 0

    # Cancelling releases the reservation: available stock becomes one.
    response = await client.post(
        f"{API}/bot/orders/{order['order_number']}/cancel",
        params={"telegram_id": 1001},
        headers=bot_h,
    )
    assert response.status_code == 200, response.text

    await db.refresh(catalog.p5)
    assert catalog.p5.available_quantity == 1
    assert catalog.p5.reserved_quantity == 0

    assert await _event_count(db, "back_in_stock") == 1
    assert await _outbox_count(db) == 2

    event = await db.scalar(
        select(ProductNotificationEvent).where(
            ProductNotificationEvent.event_type == "back_in_stock"
        )
    )
    assert event.product_snapshot["available_quantity"] == 1



async def test_notification_recipients_include_opted_out_and_exclude_blocked(
    client, db, bot_h
):
    opted_in, opted_out, blocked = await _add_customers(db)
    db.add(Customer(full_name="No Telegram ID"))
    await db.commit()

    response = await client.get(
        f"{API}/bot/customers/notification-recipients",
        headers=bot_h,
    )

    assert response.status_code == 200, response.text
    assert set(response.json()) == {opted_in.telegram_id, opted_out.telegram_id}
    assert blocked.telegram_id not in response.json()


async def test_usdt_product_notification_snapshot_preserves_decimal_balance(
    client, db, super_h, catalog
):
    await _add_customers(db)

    usdt_category = Category(name="USDT", slug="usdt")
    db.add(usdt_category)
    await db.commit()
    await db.refresh(usdt_category)

    response = await client.post(
        f"{API}/admin/products",
        headers=super_h,
        json={
            "category_id": str(usdt_category.id),
            "name": "USDT Balance",
            "pricing_mode": "usdt",
            "price": None,
            "usdt_rate": "150.000000",
            "discount_percent": "0",
            "currency": "ETB",
            "stock_quantity": "1.234567",
        },
    )
    assert response.status_code == 201, response.text

    event = await db.scalar(
        select(ProductNotificationEvent).where(
            ProductNotificationEvent.product_id == response.json()["id"]
        )
    )
    assert event is not None
    assert event.product_snapshot["pricing_mode"] == "usdt"
    assert event.product_snapshot["price"] is None
    assert event.product_snapshot["usdt_rate"] == "150.000000"
    assert event.product_snapshot["available_quantity"] == "1.234567"
