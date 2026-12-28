from tests.helpers import API, register_customer


async def _add_item(
    client, bot_h, product_id, phone, quantity=1, telegram_id=1001, customer_input=None
):
    return await client.post(
        f"{API}/bot/cart/items",
        params={"telegram_id": telegram_id},
        headers=bot_h,
        json={
            "product_id": str(product_id),
            "quantity": quantity,
            "customer_input": customer_input or {"phone_number": phone},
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


async def test_cart_rejects_invalid_ethiopian_phone_number(client, bot_h, catalog, db):
    await register_customer(client, bot_h)

    response = await _add_item(client, bot_h, catalog.p5.id, "0911")

    assert response.status_code == 422
    assert "valid Ethiopian phone number" in response.text

    catalog.p5.input_fields = [
        {"key": "recipient", "label": "Recipient", "type": "phone", "required": True}
    ]
    await db.commit()
    response = await _add_item(
        client, bot_h, catalog.p5.id, "0911", customer_input={"recipient": "0911"}
    )

    assert response.status_code == 422
    assert "valid Ethiopian phone number" in response.text


async def test_cart_enforces_safaricom_phone_type(client, bot_h, catalog, db):
    await register_customer(client, bot_h)
    catalog.p5.input_fields = [
        {
            "key": "phone_number",
            "label": "Safaricom number",
            "type": "safaricom_phone_number",
            "required": True,
        }
    ]
    await db.commit()

    rejected = await _add_item(client, bot_h, catalog.p5.id, "0911234567")
    assert rejected.status_code == 422
    assert "valid Ethiopian phone number" in rejected.text

    accepted = await _add_item(client, bot_h, catalog.p5.id, "0712345678")
    assert accepted.status_code == 201, accepted.text


async def test_cart_enforces_ethio_telecom_phone_type(client, bot_h, catalog, db):
    await register_customer(client, bot_h)
    catalog.p5.input_fields = [
        {
            "key": "phone_number",
            "label": "Ethio Telecom number",
            "type": "ethio_telecom_phone_number",
            "required": True,
        }
    ]
    await db.commit()

    rejected = await _add_item(client, bot_h, catalog.p5.id, "0712345678")
    assert rejected.status_code == 422
    assert "valid Ethiopian phone number" in rejected.text

    accepted = await _add_item(client, bot_h, catalog.p5.id, "0911234567")
    assert accepted.status_code == 201, accepted.text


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


async def test_saved_recipients_are_limited_to_five_per_customer(client, bot_h):
    await register_customer(client, bot_h, 1001)
    await register_customer(client, bot_h, 2002)

    created_ids = []
    for index in range(5):
        response = await client.post(
            f"{API}/bot/saved-recipients",
            params={"telegram_id": 1001},
            headers=bot_h,
            json={
                "label": f"Recipient {index + 1}",
                "recipient_data": {"phone_number": f"091100000{index + 1}"},
            },
        )
        assert response.status_code == 201, response.text
        created_ids.append(response.json()["id"])

    sixth = await client.post(
        f"{API}/bot/saved-recipients",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={
            "label": "Recipient 6",
            "recipient_data": {"phone_number": "0911000006"},
        },
    )
    assert sixth.status_code == 409
    assert "up to 5 recipients" in sixth.json()["detail"]

    updated = await client.patch(
        f"{API}/bot/saved-recipients/{created_ids[0]}",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={"label": "Updated recipient"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["label"] == "Updated recipient"

    other_customer = await client.post(
        f"{API}/bot/saved-recipients",
        params={"telegram_id": 2002},
        headers=bot_h,
        json={
            "label": "Their recipient",
            "recipient_data": {"phone_number": "0911222333"},
        },
    )
    assert other_customer.status_code == 201, other_customer.text

    deleted = await client.delete(
        f"{API}/bot/saved-recipients/{created_ids[0]}",
        params={"telegram_id": 1001},
        headers=bot_h,
    )
    assert deleted.status_code == 204

    replacement = await client.post(
        f"{API}/bot/saved-recipients",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={
            "label": "Replacement",
            "recipient_data": {"phone_number": "0911000099"},
        },
    )
    assert replacement.status_code == 201, replacement.text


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



async def test_gift_cart_merges_only_for_the_same_recipient(client, bot_h, catalog):
    await register_customer(client, bot_h)

    async def add_gift(phone, quantity):
        return await client.post(
            f"{API}/bot/cart/items",
            params={"telegram_id": 1001},
            headers=bot_h,
            json={
                "product_id": str(catalog.p5.id),
                "quantity": quantity,
                "customer_input": {"phone_number": "0911000001"},
                "is_gift": True,
                "recipient_data": {"phone_number": phone},
            },
        )

    first = await add_gift("0911222001", 2)
    assert first.status_code == 201, first.text

    same_recipient = await add_gift("0911222001", 3)
    assert same_recipient.status_code == 201, same_recipient.text

    other_recipient = await add_gift("0911222002", 1)
    assert other_recipient.status_code == 201, other_recipient.text

    items = other_recipient.json()["items"]
    assert len(items) == 2
    assert sorted(item["quantity"] for item in items) == [1, 5]
    assert {
        item["recipient_data"]["phone_number"] for item in items
    } == {"0911222001", "0911222002"}


async def test_cart_gift_recipient_can_be_updated_or_cleared(client, bot_h, catalog):
    await register_customer(client, bot_h)

    added = await client.post(
        f"{API}/bot/cart/items",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={
            "product_id": str(catalog.p5.id),
            "customer_input": {"phone_number": "0911000001"},
            "is_gift": True,
            "recipient_data": {"phone_number": "0911222001"},
        },
    )
    assert added.status_code == 201, added.text
    item_id = added.json()["items"][0]["id"]

    changed = await client.patch(
        f"{API}/bot/cart/items/{item_id}",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={
            "is_gift": True,
            "recipient_data": {"phone_number": "0911222002"},
        },
    )
    assert changed.status_code == 200, changed.text
    item = changed.json()["items"][0]
    assert item["is_gift"] is True
    assert item["recipient_data"] == {"phone_number": "0911222002"}

    regular = await client.patch(
        f"{API}/bot/cart/items/{item_id}",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={"is_gift": False},
    )
    assert regular.status_code == 200, regular.text
    item = regular.json()["items"][0]
    assert item["is_gift"] is False
    assert item["recipient_data"] is None


async def test_cart_checkout_preserves_gift_recipient_snapshot(
    client, bot_h, catalog
):
    await register_customer(client, bot_h)

    added = await client.post(
        f"{API}/bot/cart/items",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={
            "product_id": str(catalog.p5.id),
            "customer_input": {"phone_number": "0911000001"},
            "is_gift": True,
            "recipient_data": {
                "phone_number": "0911222001",
                "full_name": "Gift Recipient",
            },
        },
    )
    assert added.status_code == 201, added.text

    checkout = await client.post(
        f"{API}/bot/cart/checkout",
        headers=bot_h,
        json={"telegram_id": 1001},
    )
    assert checkout.status_code == 201, checkout.text

    item = checkout.json()["items"][0]
    assert item["is_gift"] is True
    assert item["recipient_snapshot"] == {
        "phone_number": "0911222001",
        "full_name": "Gift Recipient",
    }
    assert item["customer_input"] == {"phone_number": "0911000001"}



async def test_saved_gift_recipient_is_snapshotted_and_customer_scoped(
    client, bot_h, catalog
):
    await register_customer(client, bot_h, 1001)
    await register_customer(client, bot_h, 2002)

    saved = await client.post(
        f"{API}/bot/saved-recipients",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={
            "label": "Family",
            "recipient_data": {
                "phone_number": "0911222001",
                "full_name": "Original Recipient",
            },
        },
    )
    assert saved.status_code == 201, saved.text
    recipient_id = saved.json()["id"]

    unauthorized = await client.post(
        f"{API}/bot/cart/items",
        params={"telegram_id": 2002},
        headers=bot_h,
        json={
            "product_id": str(catalog.p5.id),
            "quantity": 1,
            "customer_input": {"phone_number": "0911000002"},
            "is_gift": True,
            "saved_recipient_id": recipient_id,
        },
    )
    assert unauthorized.status_code == 404

    added = await client.post(
        f"{API}/bot/cart/items",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={
            "product_id": str(catalog.p5.id),
            "quantity": 1,
            "customer_input": {"phone_number": "0911000001"},
            "is_gift": True,
            "saved_recipient_id": recipient_id,
        },
    )
    assert added.status_code == 201, added.text

    original_snapshot = {
        "phone_number": "0911222001",
        "full_name": "Original Recipient",
    }
    assert added.json()["items"][0]["recipient_data"] == original_snapshot

    updated = await client.patch(
        f"{API}/bot/saved-recipients/{recipient_id}",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={
            "recipient_data": {
                "phone_number": "0911222999",
                "full_name": "Updated Recipient",
            },
        },
    )
    assert updated.status_code == 200, updated.text

    cart = await client.get(
        f"{API}/bot/cart",
        params={"telegram_id": 1001},
        headers=bot_h,
    )
    assert cart.status_code == 200
    assert cart.json()["items"][0]["recipient_data"] == original_snapshot

    checkout = await client.post(
        f"{API}/bot/cart/checkout",
        headers=bot_h,
        json={"telegram_id": 1001},
    )
    assert checkout.status_code == 201, checkout.text
    assert checkout.json()["items"][0]["recipient_snapshot"] == original_snapshot

    deleted = await client.delete(
        f"{API}/bot/saved-recipients/{recipient_id}",
        params={"telegram_id": 1001},
        headers=bot_h,
    )
    assert deleted.status_code == 204

    order = await client.get(
        f"{API}/bot/orders/{checkout.json()['order_number']}",
        params={"telegram_id": 1001},
        headers=bot_h,
    )
    assert order.status_code == 200, order.text
    assert order.json()["items"][0]["recipient_snapshot"] == original_snapshot

async def test_cart_cannot_increase_quantity_beyond_exact_stock(
    client, bot_h, catalog, db
):
    await register_customer(client, bot_h)

    catalog.p5.stock_quantity = 5
    await db.commit()

    added = await _add_item(
        client, bot_h, catalog.p5.id, "0911000001", quantity=5
    )
    assert added.status_code == 201, added.text

    item_id = added.json()["items"][0]["id"]
    updated = await client.patch(
        f"{API}/bot/cart/items/{item_id}",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={"quantity": 6},
    )

    assert updated.status_code == 409
    assert "available" in updated.json()["detail"].lower()

