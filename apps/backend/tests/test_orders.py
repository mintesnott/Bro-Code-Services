import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, update

from app.models import Category, Order, Product
from app.models.admin_assignment import OrderAssignment
from app.models.public_activity import PublicActivityOutbox
from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
)
from app.models.wallet import WalletAccount, WalletTransaction
from tests.helpers import (
    API,
    claim,
    get_order,
    ingest,
    pending_review,
    place_order,
    register_customer,
)


async def _expire(db, order_number: str):
    await db.execute(update(Order).where(Order.order_number == order_number)
                     .values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
    await db.commit()


async def test_expire_if_due_rejects_naive_timestamp(db):
    from app.services.orders import expire_if_due

    with pytest.raises(ValueError, match="timezone-aware"):
        await expire_if_due(db, Order(), now=datetime(2026, 1, 1))


async def test_expire_stale_orders_rejects_naive_timestamp(db):
    from app.services.orders import expire_stale_orders

    with pytest.raises(ValueError, match="timezone-aware"):
        await expire_stale_orders(db, now=datetime(2026, 1, 1))


async def test_order_snapshots_price_and_total(client, bot_h, db, catalog):
    await register_customer(client, bot_h)
    order = await place_order(client, bot_h, catalog.p5.id, quantity=3)
    assert order["status"] == "pending_payment"
    assert float(order["total_amount"]) == 15.0
    assert order["items"][0]["product_name"] == "5 Birr Daily"
    assert order["order_number"].startswith("BC-")

    announcements = list(
        await db.scalars(
            select(PublicActivityOutbox).where(
                PublicActivityOutbox.event_type == "order_created"
            )
        )
    )
    assert len(announcements) == 1
    announcement = announcements[0]
    assert announcement.event_key.startswith("order_created:")
    assert announcement.payload["order_number"] == (
        order["order_number"][:3] + "***" + order["order_number"][-2:]
    )
    assert announcement.payload["product_names"] == ["5 Birr Daily"]
    assert announcement.payload["amount"] == "15.00"
    assert announcement.payload["currency"] == "ETB"

    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 1000
    assert catalog.p5.reserved_quantity == 3
    assert catalog.p5.available_quantity == 997


async def test_required_input_and_inactive_products_are_rejected(client, bot_h, super_h, catalog):
    await register_customer(client, bot_h)
    r = await client.post(f"{API}/bot/orders", headers=bot_h, json={
        "telegram_id": 1001, "items": [{"product_id": str(catalog.p5.id)}]})
    assert r.status_code == 422  # phone_number is required

    await client.patch(f"{API}/admin/products/{catalog.p5.id}", json={"is_active": False}, headers=super_h)
    r = await client.post(f"{API}/bot/orders", headers=bot_h, json={
        "telegram_id": 1001, "items": [{"product_id": str(catalog.p5.id), "customer_input": {"phone_number": "0911"}}]})
    assert r.status_code == 422


async def test_quantity_and_unknown_customer_validation(client, bot_h, catalog):
    await register_customer(client, bot_h)
    for qty in (0, 21):
        r = await client.post(f"{API}/bot/orders", headers=bot_h, json={
            "telegram_id": 1001, "items": [{"product_id": str(catalog.p5.id), "quantity": qty}]})
        assert r.status_code == 422
    r = await client.post(f"{API}/bot/orders", headers=bot_h, json={
        "telegram_id": 999, "items": [{"product_id": str(catalog.p5.id), "customer_input": {"phone_number": "0911"}}]})
    assert r.status_code == 404  # customer not registered


async def test_customers_cannot_see_each_others_orders(client, bot_h, catalog):
    await register_customer(client, bot_h, 1001)
    await register_customer(client, bot_h, 2002)
    order = await place_order(client, bot_h, catalog.p5.id, telegram_id=1001)
    r = await client.get(f"{API}/bot/orders/{order['order_number']}", params={"telegram_id": 2002}, headers=bot_h)
    assert r.status_code == 404
    r = await claim(client, bot_h, order["order_number"], "STOLEN001", telegram_id=2002)
    assert r.status_code == 404


async def test_bot_endpoints_require_the_bot_key(client, catalog):
    assert (await client.put(f"{API}/bot/customers", json={"telegram_id": 1, "full_name": "x"})).status_code == 401
    r = await client.put(f"{API}/bot/customers", json={"telegram_id": 1, "full_name": "x"}, headers={"X-Bot-Key": "wrong"})
    assert r.status_code == 401


async def test_customer_can_cancel_pending_order_once(client, bot_h, db, catalog):
    await register_customer(client, bot_h)
    order = await place_order(client, bot_h, catalog.p5.id)
    url = f"{API}/bot/orders/{order['order_number']}/cancel"
    r = await client.post(url, params={"telegram_id": 1001}, headers=bot_h)
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert (await client.post(url, params={"telegram_id": 1001}, headers=bot_h)).status_code == 409

    announcements = list(
        await db.scalars(
            select(PublicActivityOutbox).where(
                PublicActivityOutbox.event_type == "order_cancelled"
            )
        )
    )
    assert len(announcements) == 1
    announcement = announcements[0]
    assert announcement.event_key == f"order_cancelled:{r.json()['id']}"
    assert announcement.payload["product_names"] == ["5 Birr Daily"]
    assert announcement.payload["amount"] == "5.00"
    assert announcement.payload["currency"] == "ETB"
    assert (await claim(client, bot_h, order["order_number"], "AFTERCANCEL")).status_code == 409
    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 1000
    assert catalog.p5.reserved_quantity == 0
    assert catalog.p5.available_quantity == 1000


async def test_paid_order_cannot_be_cancelled_by_customer(client, bot_h, device_h, catalog):
    await register_customer(client, bot_h)
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], "PAIDORDER1")
    await ingest(client, device_h, "PAIDORDER1", "5.00")
    r = await client.post(f"{API}/bot/orders/{order['order_number']}/cancel", params={"telegram_id": 1001}, headers=bot_h)
    assert r.status_code == 409


async def test_order_expiry_changes_roll_back_with_caller_transaction(
    client, bot_h, db, catalog
):
    from app.models.order import InventoryStatus, OrderStatus
    from app.services.orders import expire_stale_orders

    await register_customer(client, bot_h)
    created = await place_order(client, bot_h, catalog.p5.id)
    await _expire(db, created["order_number"])

    order = await db.scalar(
        select(Order).where(Order.order_number == created["order_number"])
    )
    assert order is not None
    await db.refresh(catalog.p5)
    assert catalog.p5.reserved_quantity == 1

    expired_count = await expire_stale_orders(db)

    assert expired_count == 1
    assert order.status == OrderStatus.EXPIRED
    assert order.inventory_status == InventoryStatus.RELEASED

    await db.refresh(catalog.p5)
    assert catalog.p5.reserved_quantity == 0

    await db.rollback()

    await db.refresh(order)
    await db.refresh(catalog.p5)

    assert order.status == OrderStatus.PENDING_PAYMENT
    assert order.inventory_status == InventoryStatus.RESERVED
    assert catalog.p5.reserved_quantity == 1


async def test_order_expiry_respects_batch_limit_and_catches_up(
    client, bot_h, db, catalog
):
    from app.models import OrderStatus
    from app.services.orders import expire_stale_orders

    await register_customer(client, bot_h)

    first = await place_order(client, bot_h, catalog.p5.id)
    second = await place_order(client, bot_h, catalog.p5.id)

    await _expire(db, first["order_number"])
    await _expire(db, second["order_number"])

    orders = list(
        await db.scalars(
            select(Order).where(
                Order.order_number.in_(
                    (first["order_number"], second["order_number"])
                )
            )
        )
    )
    assert len(orders) == 2

    expired_count = await expire_stale_orders(db, limit=1)
    assert expired_count == 1

    await db.commit()

    await db.refresh(orders[0])
    await db.refresh(orders[1])

    statuses = {order.status for order in orders}
    assert statuses == {OrderStatus.EXPIRED, OrderStatus.PENDING_PAYMENT}

    expired_count = await expire_stale_orders(db, limit=1)
    assert expired_count == 1

    await db.commit()

    for order in orders:
        await db.refresh(order)
        assert order.status == OrderStatus.EXPIRED


async def test_pending_order_expires_when_read(client, bot_h, db, catalog):
    await register_customer(client, bot_h)
    order = await place_order(client, bot_h, catalog.p5.id)
    await _expire(db, order["order_number"])
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "expired"
    await db.refresh(catalog.p5)
    assert catalog.p5.reserved_quantity == 0
    assert catalog.p5.stock_quantity == 1000


async def test_overdue_order_with_pending_payment_does_not_expire(client, bot_h, db, catalog):
    await register_customer(client, bot_h)
    order = await place_order(client, bot_h, catalog.p5.id)

    claim_response = await claim(client, bot_h, order["order_number"], "EXPIRYPENDING1")
    assert claim_response.status_code == 201

    await _expire(db, order["order_number"])

    # Reading the order must not expire an order with a submitted claim.
    current = await get_order(client, bot_h, order["order_number"])
    assert current["status"] == "payment_submitted"

    # The scheduled expiration pass must protect it too.
    from app.services.orders import expire_stale_orders
    await expire_stale_orders(db)

    current = await get_order(client, bot_h, order["order_number"])
    assert current["status"] == "payment_submitted"

    await db.refresh(catalog.p5)
    assert catalog.p5.reserved_quantity == 1


async def test_admin_list_expires_stale_orders(client, bot_h, db, super_h, catalog):
    await register_customer(client, bot_h)
    order = await place_order(client, bot_h, catalog.p5.id)
    await _expire(db, order["order_number"])
    r = await client.get(f"{API}/admin/orders", params={"status": "expired"}, headers=super_h)
    assert r.status_code == 200, r.text
    assert [o["order_number"] for o in r.json()["items"]] == [order["order_number"]]
    await db.refresh(catalog.p5)
    assert catalog.p5.reserved_quantity == 0
    assert catalog.p5.stock_quantity == 1000


async def test_payment_after_expiry_goes_to_review_not_auto_verify(client, bot_h, device_h, db, super_h, catalog):
    await register_customer(client, bot_h)
    order = await place_order(client, bot_h, catalog.p5.id)
    await _expire(db, order["order_number"])
    r = await claim(client, bot_h, order["order_number"], "LATEPAY001")
    assert r.status_code == 201
    await ingest(client, device_h, "LATEPAY001", "5.00")
    review = await pending_review(client, super_h)
    assert len(review) == 1 and "expired" in review[0]["review_reason"]
    await db.refresh(catalog.p5)
    assert catalog.p5.reserved_quantity == 0
    assert catalog.p5.stock_quantity == 1000


async def test_inactive_receiving_account_is_not_offered_to_customers(client, bot_h, super_h, catalog):
    await register_customer(client, bot_h)
    ids = []
    for label in ("Active", "Retired"):
        r = await client.post(f"{API}/admin/receiving-accounts", headers=super_h, json={
            "method": "telebirr", "label": label, "account_name": "Test", "account_number": "0900000000"})
        ids.append(r.json()["id"])
    await client.patch(f"{API}/admin/receiving-accounts/{ids[1]}", json={"is_active": False}, headers=super_h)

    order = await place_order(client, bot_h, catalog.p5.id)
    offered = [a["id"] for a in order["payment_accounts"]]
    assert ids[0] in offered and ids[1] not in offered
    # historical records stay readable for admins
    all_accounts = (await client.get(f"{API}/admin/receiving-accounts", headers=super_h)).json()
    assert ids[1] in [a["id"] for a in all_accounts]

async def test_order_rejects_quantity_above_available_stock(client, bot_h, super_h, db, catalog):
    await register_customer(client, bot_h)

    r = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        json={"stock_quantity": 2},
        headers=super_h,
    )
    assert r.status_code == 200

    r = await client.post(f"{API}/bot/orders", headers=bot_h, json={
        "telegram_id": 1001,
        "items": [{
            "product_id": str(catalog.p5.id),
            "quantity": 3,
            "customer_input": {"phone_number": "0911000000"},
        }],
    })
    assert r.status_code == 409
    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 2
    assert catalog.p5.reserved_quantity == 0
    assert catalog.p5.available_quantity == 2


async def test_duplicate_product_lines_reserve_their_combined_quantity(client, bot_h, db, catalog):
    await register_customer(client, bot_h)

    r = await client.post(f"{API}/bot/orders", headers=bot_h, json={
        "telegram_id": 1001,
        "items": [
            {
                "product_id": str(catalog.p5.id),
                "quantity": 2,
                "customer_input": {"phone_number": "0911000000"},
            },
            {
                "product_id": str(catalog.p5.id),
                "quantity": 3,
                "customer_input": {"phone_number": "0911000000"},
            },
        ],
    })
    assert r.status_code == 201
    assert len(r.json()["items"]) == 2
    assert sum(item["quantity"] for item in r.json()["items"]) == 5

    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 1000
    assert catalog.p5.reserved_quantity == 5
    assert catalog.p5.available_quantity == 995


async def test_admin_cannot_reduce_stock_below_reserved_quantity(client, bot_h, super_h, db, catalog):
    await register_customer(client, bot_h)
    await place_order(client, bot_h, catalog.p5.id, quantity=5)

    r = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        json={"stock_quantity": 4},
        headers=super_h,
    )
    assert r.status_code == 409

    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 1000
    assert catalog.p5.reserved_quantity == 5
    assert catalog.p5.available_quantity == 995


async def test_concurrent_orders_cannot_oversell_stock(
    client, bot_h, super_h, db, catalog
):
    await register_customer(client, bot_h, telegram_id=2001)
    await register_customer(client, bot_h, telegram_id=2002)

    stock_response = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        json={"stock_quantity": 1},
        headers=super_h,
    )
    assert stock_response.status_code == 200

    async def submit_order(telegram_id):
        return await client.post(
            f"{API}/bot/orders",
            headers=bot_h,
            json={
                "telegram_id": telegram_id,
                "items": [{
                    "product_id": str(catalog.p5.id),
                    "quantity": 1,
                    "customer_input": {"phone_number": "0911000000"},
                }],
            },
        )

    responses = await asyncio.gather(
        submit_order(2001),
        submit_order(2002),
    )

    assert sorted(response.status_code for response in responses) == [201, 409]

    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 1
    assert catalog.p5.reserved_quantity == 1
    assert catalog.p5.available_quantity == 0


async def test_admin_updates_order_item_fulfillment_independently(
    client, bot_h, catalog, admin_h
):
    await register_customer(client, bot_h)
    order = await place_order(client, bot_h, catalog.p5.id)
    item_id = order["items"][0]["id"]

    response = await client.post(
        f"{API}/admin/orders/{order['order_number']}/items/{item_id}/fulfillment",
        json={"status": "processing"},
        headers=admin_h,
    )
    assert response.status_code == 200, response.text
    assert response.json()["id"] == item_id
    assert response.json()["fulfillment_status"] == "processing"

    detail = await client.get(
        f"{API}/admin/orders/{order['order_number']}",
        headers=admin_h,
    )
    assert detail.status_code == 200
    assert detail.json()["items"][0]["fulfillment_status"] == "processing"
    assert detail.json()["status"] == "pending_payment"


async def test_delivery_completed_is_announced_only_after_all_items_are_delivered(
    client, bot_h, catalog, admin_h, db
):
    await register_customer(client, bot_h)
    response = await client.post(
        f"{API}/bot/orders",
        headers=bot_h,
        json={
            "telegram_id": 1001,
            "items": [
                {
                    "product_id": str(catalog.p5.id),
                    "customer_input": {"phone_number": "0911234567"},
                },
                {
                    "product_id": str(catalog.p10.id),
                    "customer_input": {"phone_number": "0922234567"},
                },
            ],
        },
    )
    assert response.status_code == 201, response.text
    order_data = response.json()
    assert len(order_data["items"]) == 2

    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )
    item_ids = [item["id"] for item in order_data["items"]]

    async def completion_events():
        return list(
            await db.scalars(
                select(PublicActivityOutbox).where(
                    PublicActivityOutbox.event_type == "delivery_completed"
                )
            )
        )

    assert await completion_events() == []

    first = await client.post(
        f"{API}/admin/orders/{order_data['order_number']}/items/{item_ids[0]}/fulfillment",
        json={"status": "delivered"},
        headers=admin_h,
    )
    assert first.status_code == 200, first.text
    assert await completion_events() == []

    second = await client.post(
        f"{API}/admin/orders/{order_data['order_number']}/items/{item_ids[1]}/fulfillment",
        json={"status": "delivered"},
        headers=admin_h,
    )
    assert second.status_code == 200, second.text

    events = await completion_events()
    assert len(events) == 1
    event = events[0]
    assert event.event_key == f"delivery_completed:{order.id}"
    assert event.payload["order_number"] == (
        order_data["order_number"][:3] + "***" + order_data["order_number"][-2:]
    )
    assert "product_names" not in event.payload
    assert "amount" not in event.payload
    assert "currency" not in event.payload

    repeated = await client.post(
        f"{API}/admin/orders/{order_data['order_number']}/items/{item_ids[1]}/fulfillment",
        json={"status": "delivered"},
        headers=admin_h,
    )
    assert repeated.status_code == 200, repeated.text
    assert len(await completion_events()) == 1


async def test_admin_cannot_update_item_from_another_order(
    client, bot_h, catalog, admin_h
):
    await register_customer(client, bot_h)
    first_order = await place_order(client, bot_h, catalog.p5.id)
    second_order = await place_order(client, bot_h, catalog.p10.id)

    item_id = first_order["items"][0]["id"]
    response = await client.post(
        f"{API}/admin/orders/{second_order['order_number']}/items/{item_id}/fulfillment",
        json={"status": "delivered"},
        headers=admin_h,
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Order item not found"


async def test_admin_fulfillment_rejects_invalid_status(
    client, bot_h, catalog, super_h
):
    await register_customer(client, bot_h)
    order = await place_order(client, bot_h, catalog.p5.id)
    item_id = order["items"][0]["id"]

    response = await client.post(
        f"{API}/admin/orders/{order['order_number']}/items/{item_id}/fulfillment",
        json={"status": "unknown"},
        headers=super_h,
    )
    assert response.status_code == 422



async def test_fulfillment_update_requires_admin_authentication(
    client, bot_h, catalog
):
    await register_customer(client, bot_h)
    order = await place_order(client, bot_h, catalog.p5.id)
    item_id = order["items"][0]["id"]

    response = await client.post(
        f"{API}/admin/orders/{order['order_number']}/items/{item_id}/fulfillment",
        json={"status": "processing"},
    )
    assert response.status_code == 401


async def test_admin_cannot_update_order_assigned_to_another_admin(
    client, bot_h, catalog, admin_h, db
):
    await register_customer(client, bot_h)
    order_data = await place_order(client, bot_h, catalog.p5.id)

    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )
    db.add(
        OrderAssignment(
            order_id=order.id,
            assigned_admin_telegram_id=987654321,
        )
    )
    await db.commit()

    item_id = order_data["items"][0]["id"]
    response = await client.post(
        f"{API}/admin/orders/{order_data['order_number']}/items/{item_id}/fulfillment",
        json={"status": "processing"},
        headers=admin_h,
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Order not found"


async def test_regular_admin_completion_triggers_milestone_reward(
    client, bot_h, device_h, catalog, super_h, db
):
    await register_customer(client, bot_h)
    first = await place_order(client, bot_h, catalog.p5.id)
    second = await place_order(client, bot_h, catalog.p5.id)

    for order, reference in ((first, "MILESTONEADMIN01"), (second, "MILESTONEADMIN02")):
        await claim(client, bot_h, order["order_number"], reference)
        await ingest(client, device_h, reference, "5.00")

    now = datetime.now(UTC)
    campaign = RewardCampaign(
        name="Regular admin route milestone test",
        campaign_type=CampaignType.MILESTONE,
        reward_type="STORE_CREDIT",
        reward_value=Decimal("25.00"),
        reward_cost=Decimal("10.00"),
        currency="ETB",
        minimum_paid_orders=2,
        max_winners=1,
        budget_limit=Decimal("10.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=1),
        is_active=True,
    )
    db.add(campaign)
    await db.commit()

    for order in (first, second):
        url = f"{API}/admin/orders/{order['order_number']}/status"
        response = await client.post(
            url, json={"status": "processing"}, headers=super_h
        )
        assert response.status_code == 200, response.text
        response = await client.post(url, json={"status": "completed"}, headers=super_h)
        assert response.status_code == 200, response.text

        retry = await client.post(
            url, json={"status": "completed"}, headers=super_h
        )
        assert retry.status_code == 409
        assert retry.json()["detail"] == (
            "Cannot move an order from completed to completed"
        )

    confirmed_orders = list(
        (
            await db.scalars(
                select(Order).where(
                    Order.order_number.in_(
                        [first["order_number"], second["order_number"]]
                    )
                )
            )
        ).all()
    )
    confirmation_events = list(
        (
            await db.scalars(
                select(PublicActivityOutbox).where(
                    PublicActivityOutbox.event_type == "order_confirmed"
                )
            )
        ).all()
    )
    assert len(confirmation_events) == 2

    expected_event_keys = {
        f"order_confirmed:{order.id}" for order in confirmed_orders
    }
    assert {event.event_key for event in confirmation_events} == expected_event_keys

    expected_order_numbers = {
        order.order_number[:3] + "***" + order.order_number[-2:]
        for order in confirmed_orders
    }
    assert {
        event.payload["order_number"] for event in confirmation_events
    } == expected_order_numbers

    for event in confirmation_events:
        assert event.payload["product_names"]
        assert event.payload["amount"] == "5.00"
        assert event.payload["currency"] == "ETB"

    completion_events = list(
        (
            await db.scalars(
                select(PublicActivityOutbox).where(
                    PublicActivityOutbox.event_type == "delivery_completed"
                )
            )
        ).all()
    )
    assert len(completion_events) == 2
    expected_completion_order_numbers = {
        f"delivery_completed:{order.id}": (
            order.order_number[:3] + "***" + order.order_number[-2:]
        )
        for order in confirmed_orders
    }
    assert {
        event.event_key: event.payload["order_number"]
        for event in completion_events
    } == expected_completion_order_numbers

    claims = list(
        (
            await db.scalars(
                select(RewardClaim).where(RewardClaim.campaign_id == campaign.id)
            )
        ).all()
    )
    assert len(claims) == 1
    assert claims[0].status == RewardClaimStatus.FULFILLED

    wallet = await db.scalar(
        select(WalletAccount).where(
            WalletAccount.customer_id == claims[0].customer_id,
            WalletAccount.currency == "ETB",
        )
    )
    assert wallet is not None
    assert wallet.balance == Decimal("25.00")

    transactions = list(
        (
            await db.scalars(
                select(WalletTransaction).where(
                    WalletTransaction.source_id == claims[0].id
                )
            )
        ).all()
    )
    assert len(transactions) == 1



async def test_direct_order_preserves_gift_recipient_snapshot(client, bot_h, catalog):
    await register_customer(client, bot_h)

    response = await client.post(
        f"{API}/bot/orders",
        headers=bot_h,
        json={
            "telegram_id": 1001,
            "items": [{
                "product_id": str(catalog.p5.id),
                "quantity": 1,
                "customer_input": {"phone_number": "0911000001"},
                "is_gift": True,
                "recipient_data": {
                    "phone_number": "0911222001",
                    "full_name": "Gift Recipient",
                },
            }],
        },
    )
    assert response.status_code == 201, response.text

    item = response.json()["items"][0]
    assert item["is_gift"] is True
    assert item["recipient_snapshot"] == {
        "phone_number": "0911222001",
        "full_name": "Gift Recipient",
    }
    assert item["customer_input"] == {"phone_number": "0911000001"}


async def _place_mobile_card_order(client, bot_h, db, catalog, face_value=200):
    catalog.p5.pricing_mode = "mobile_card"
    catalog.p5.discount_percent = Decimal("20.00")
    catalog.p5.currency = "ETB"
    catalog.p5.stock_quantity = 500
    catalog.p5.reserved_quantity = 0
    await db.commit()

    await register_customer(client, bot_h)
    response = await client.post(
        f"{API}/bot/orders",
        headers=bot_h,
        json={
            "telegram_id": 1001,
            "items": [{
                "product_id": str(catalog.p5.id),
                "quantity": 1,
                "face_value": face_value,
                "customer_input": {"phone_number": "0911000000"},
            }],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_mobile_card_face_value_is_reserved_and_released(
    client, bot_h, db, catalog
):
    from app.models.order import InventoryStatus
    from app.services.inventory import release_order_inventory

    created = await _place_mobile_card_order(client, bot_h, db, catalog, 200)

    assert Decimal(created["total_amount"]) == Decimal("160.00")
    assert created["items"][0]["face_value"] == 200
    assert created["items"][0]["quantity"] == 1

    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 500
    assert catalog.p5.reserved_quantity == 200
    assert catalog.p5.available_quantity == 300

    order = await db.scalar(
        select(Order).where(Order.order_number == created["order_number"])
    )
    await release_order_inventory(db, order)
    await db.flush()

    await db.refresh(catalog.p5)
    assert order.inventory_status == InventoryStatus.RELEASED
    assert catalog.p5.stock_quantity == 500
    assert catalog.p5.reserved_quantity == 0
    assert catalog.p5.available_quantity == 500


async def _place_usdt_order(client, bot_h, db, amount="1.234567"):
    category = Category(name="USDT", slug="usdt")
    product = Product(
        category=category,
        name="USDT Test Product",
        pricing_mode="usdt",
        price=None,
        cost_price=None,
        usdt_rate=Decimal("150.000000"),
        currency="ETB",
        discount_percent=Decimal("0.00"),
        stock_quantity=Decimal("10.000000"),
        reserved_quantity=Decimal("0.000000"),
        input_fields=None,
    )
    db.add_all([category, product])
    await db.commit()
    await db.refresh(product)

    await register_customer(client, bot_h)
    response = await client.post(
        f"{API}/bot/orders",
        headers=bot_h,
        json={
            "telegram_id": 1001,
            "items": [{
                "product_id": str(product.id),
                "quantity": 1,
                "usdt_amount": amount,
                "customer_input": {},
            }],
        },
    )
    assert response.status_code == 201, response.text
    return response.json(), product


async def test_usdt_inventory_reserves_and_releases_fractional_amount(
    client, bot_h, db
):
    from app.models.order import InventoryStatus
    from app.services.inventory import release_order_inventory

    created, product = await _place_usdt_order(client, bot_h, db)
    amount = Decimal("1.234567")

    assert Decimal(created["total_amount"]) == Decimal(186)
    await db.refresh(product)
    assert product.stock_quantity == Decimal("10.000000")
    assert product.reserved_quantity == amount
    assert product.available_quantity == Decimal("8.765433")

    order = await db.scalar(
        select(Order).where(Order.order_number == created["order_number"])
    )
    await release_order_inventory(db, order)
    await db.flush()
    await db.refresh(product)

    assert order.inventory_status == InventoryStatus.RELEASED
    assert product.stock_quantity == Decimal("10.000000")
    assert product.reserved_quantity == Decimal("0.000000")
    assert product.available_quantity == Decimal("10.000000")


async def test_usdt_inventory_commit_deducts_fractional_amount(
    client, bot_h, db
):
    from app.models.order import InventoryStatus
    from app.services.inventory import commit_order_inventory

    created, product = await _place_usdt_order(client, bot_h, db)
    order = await db.scalar(
        select(Order).where(Order.order_number == created["order_number"])
    )

    await commit_order_inventory(db, order)
    await db.flush()
    await db.refresh(product)

    assert order.inventory_status == InventoryStatus.COMMITTED
    assert product.stock_quantity == Decimal("8.765433")
    assert product.reserved_quantity == Decimal("0.000000")
    assert product.available_quantity == Decimal("8.765433")


async def test_usdt_late_commit_reacquires_fractional_amount(
    client, bot_h, db
):
    from app.models.order import InventoryStatus
    from app.services.inventory import (
        commit_late_order_inventory,
        release_order_inventory,
    )

    created, product = await _place_usdt_order(client, bot_h, db)
    order = await db.scalar(
        select(Order).where(Order.order_number == created["order_number"])
    )

    await release_order_inventory(db, order)
    await db.flush()
    await db.refresh(product)
    assert product.reserved_quantity == Decimal("0.000000")

    await commit_late_order_inventory(db, order)
    await db.flush()
    await db.refresh(product)

    assert order.inventory_status == InventoryStatus.COMMITTED
    assert product.stock_quantity == Decimal("8.765433")
    assert product.reserved_quantity == Decimal("0.000000")
    assert product.available_quantity == Decimal("8.765433")


async def test_mobile_card_commit_deducts_face_value_from_stock(
    client, bot_h, db, catalog
):
    from app.models.order import InventoryStatus
    from app.services.inventory import commit_order_inventory

    created = await _place_mobile_card_order(client, bot_h, db, catalog, 200)
    order = await db.scalar(
        select(Order).where(Order.order_number == created["order_number"])
    )

    await commit_order_inventory(db, order)
    await db.flush()

    await db.refresh(catalog.p5)
    assert order.inventory_status == InventoryStatus.COMMITTED
    assert catalog.p5.stock_quantity == 300
    assert catalog.p5.reserved_quantity == 0
    assert catalog.p5.available_quantity == 300


async def test_mobile_card_late_commit_reacquires_face_value(
    client, bot_h, db, catalog
):
    from app.models.order import InventoryStatus
    from app.services.inventory import (
        commit_late_order_inventory,
        release_order_inventory,
    )

    created = await _place_mobile_card_order(client, bot_h, db, catalog, 200)
    order = await db.scalar(
        select(Order).where(Order.order_number == created["order_number"])
    )

    await release_order_inventory(db, order)
    await db.flush()
    await db.refresh(catalog.p5)
    assert catalog.p5.reserved_quantity == 0

    await commit_late_order_inventory(db, order)
    await db.flush()

    await db.refresh(catalog.p5)
    assert order.inventory_status == InventoryStatus.COMMITTED
    assert catalog.p5.stock_quantity == 300
    assert catalog.p5.reserved_quantity == 0
    assert catalog.p5.available_quantity == 300


async def test_admin_cannot_reduce_mobile_card_stock_below_reserved_face_value(
    client, bot_h, super_h, db, catalog
):
    await _place_mobile_card_order(client, bot_h, db, catalog, face_value=200)

    response = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        headers=super_h,
        json={"stock_quantity": 199},
    )
    assert response.status_code == 409
    assert "200" in response.text

    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 500
    assert catalog.p5.reserved_quantity == 200
    assert catalog.p5.available_quantity == 300
