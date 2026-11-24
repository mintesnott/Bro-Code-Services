from tests.helpers import API, register_customer


async def _add_item(client, bot_h, product_id, phone, quantity=1, telegram_id=1001):
    return await client.post(
        f"{API}/bot/cart/items",
        params={"telegram_id": telegram_id},
        headers=bot_h,
        json={
            "product_id": str(product_id),
            "quantity": quantity,
            "customer_input": {"phone_number": phone},
        },
    )


async def test_cart_supports_multiple_products_and_recipients(client, bot_h, catalog):
    await register_customer(client, bot_h)

    first = await _add_item(client, bot_h, catalog.p5.id, "0911000001", quantity=2)
    assert first.status_code == 201, first.text

    second = await _add_item(client, bot_h, catalog.p10.id, "0911000002")
    assert second.status_code == 201, second.text

    third = await _add_item(client, bot_h, catalog.p5.id, "0911000003")
    assert third.status_code == 201, third.text

    cart = third.json()
    assert len(cart["items"]) == 3
    assert cart["subtotal_amount"] == "25.00"
    assert {item["customer_input"]["phone_number"] for item in cart["items"]} == {
        "0911000001", "0911000002", "0911000003"
    }


async def test_cart_merges_same_product_and_recipient(client, bot_h, catalog):
    await register_customer(client, bot_h)

    first = await _add_item(client, bot_h, catalog.p5.id, "0911000001", quantity=2)
    assert first.status_code == 201, first.text

    second = await _add_item(client, bot_h, catalog.p5.id, "0911000001", quantity=3)
    assert second.status_code == 201, second.text

    items = second.json()["items"]
    assert len(items) == 1
    assert items[0]["quantity"] == 5


async def test_cart_item_update_validates_and_changes_quantity_and_input(
    client, bot_h, catalog
):
    await register_customer(client, bot_h)
    added = await _add_item(client, bot_h, catalog.p5.id, "0911000001")
    item_id = added.json()["items"][0]["id"]

    updated = await client.patch(
        f"{API}/bot/cart/items/{item_id}",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={
            "quantity": 4,
            "customer_input": {"phone_number": "0911000099"},
        },
    )
    assert updated.status_code == 200, updated.text
    item = updated.json()["items"][0]
    assert item["quantity"] == 4
    assert item["customer_input"]["phone_number"] == "0911000099"

    invalid = await client.patch(
        f"{API}/bot/cart/items/{item_id}",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={"quantity": 0},
    )
    assert invalid.status_code == 422


async def test_cart_and_saved_recipients_are_customer_scoped(client, bot_h, catalog):
    await register_customer(client, bot_h, 1001)
    await register_customer(client, bot_h, 2002)

    added = await _add_item(client, bot_h, catalog.p5.id, "0911000001", telegram_id=1001)
    item_id = added.json()["items"][0]["id"]

    other_cart = await client.get(
        f"{API}/bot/cart",
        params={"telegram_id": 2002},
        headers=bot_h,
    )
    assert other_cart.status_code == 200
    assert other_cart.json()["items"] == []

    stolen_update = await client.patch(
        f"{API}/bot/cart/items/{item_id}",
        params={"telegram_id": 2002},
        headers=bot_h,
        json={"quantity": 2},
    )
    assert stolen_update.status_code == 404

    saved = await client.post(
        f"{API}/bot/saved-recipients",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={
            "label": "Family",
            "recipient_data": {"phone_number": "0911000001"},
        },
    )
    assert saved.status_code == 201, saved.text

    recipient_id = saved.json()["id"]
    stolen_recipient = await client.patch(
        f"{API}/bot/saved-recipients/{recipient_id}",
        params={"telegram_id": 2002},
        headers=bot_h,
        json={"label": "Stolen"},
    )
    assert stolen_recipient.status_code == 404


async def test_saved_recipient_can_be_created_updated_listed_and_deleted(
    client, bot_h
):
    await register_customer(client, bot_h)

    created = await client.post(
        f"{API}/bot/saved-recipients",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={
            "label": "Family",
            "recipient_data": {"phone_number": "0911000001"},
        },
    )
    assert created.status_code == 201, created.text
    recipient_id = created.json()["id"]

    listed = await client.get(
        f"{API}/bot/saved-recipients",
        params={"telegram_id": 1001},
        headers=bot_h,
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    updated = await client.patch(
        f"{API}/bot/saved-recipients/{recipient_id}",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={
            "label": "Brother",
            "recipient_data": {"phone_number": "0911000099"},
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["label"] == "Brother"
    assert updated.json()["recipient_data"]["phone_number"] == "0911000099"

    deleted = await client.delete(
        f"{API}/bot/saved-recipients/{recipient_id}",
        params={"telegram_id": 1001},
        headers=bot_h,
    )
    assert deleted.status_code == 204

    listed_again = await client.get(
        f"{API}/bot/saved-recipients",
        params={"telegram_id": 1001},
        headers=bot_h,
    )
    assert listed_again.json() == []


async def test_cart_checkout_creates_one_order_and_clears_cart(client, bot_h, catalog):
    await register_customer(client, bot_h)

    await _add_item(client, bot_h, catalog.p5.id, "0911000001", quantity=2)
    await _add_item(client, bot_h, catalog.p10.id, "0911000002", quantity=1)

    checkout = await client.post(
        f"{API}/bot/cart/checkout",
        headers=bot_h,
        json={"telegram_id": 1001},
    )
    assert checkout.status_code == 201, checkout.text

    order = checkout.json()
    assert len(order["items"]) == 2
    assert order["total_amount"] == "20.00"
    assert sum(item["quantity"] for item in order["items"]) == 3

    cart = await client.get(
        f"{API}/bot/cart",
        params={"telegram_id": 1001},
        headers=bot_h,
    )
    assert cart.status_code == 200
    assert cart.json()["items"] == []


async def test_empty_cart_checkout_is_rejected(client, bot_h):
    await register_customer(client, bot_h)

    checkout = await client.post(
        f"{API}/bot/cart/checkout",
        headers=bot_h,
        json={"telegram_id": 1001},
    )
    assert checkout.status_code == 409


async def test_cart_stock_limit_counts_all_recipient_lines(
    client, bot_h, catalog, db
):
    await register_customer(client, bot_h)

    catalog.p5.stock_quantity = 5
    await db.commit()

    first = await _add_item(
        client, bot_h, catalog.p5.id, "0911000001", quantity=3
    )
    assert first.status_code == 201, first.text

    second = await _add_item(
        client, bot_h, catalog.p5.id, "0911000002", quantity=3
    )
    assert second.status_code == 409
    assert "available" in second.json()["detail"].lower()


async def test_cart_update_stock_limit_counts_other_recipient_lines(
    client, bot_h, catalog, db
):
    await register_customer(client, bot_h)

    catalog.p5.stock_quantity = 5
    await db.commit()

    first = await _add_item(
        client, bot_h, catalog.p5.id, "0911000001", quantity=2
    )
    assert first.status_code == 201, first.text

    second = await _add_item(
        client, bot_h, catalog.p5.id, "0911000002", quantity=2
    )
    assert second.status_code == 201, second.text

    first_item_id = next(
        item["id"]
        for item in second.json()["items"]
        if item["customer_input"]["phone_number"] == "0911000001"
    )

    updated = await client.patch(
        f"{API}/bot/cart/items/{first_item_id}",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={"quantity": 4},
    )

    assert updated.status_code == 409
    assert "available" in updated.json()["detail"].lower()
