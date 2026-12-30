from tests.helpers import API, place_order, register_customer


async def test_cannot_delete_category_with_children_or_products(client, super_h, catalog):
    assert (await client.delete(f"{API}/admin/categories/{catalog.root.id}", headers=super_h)).status_code == 409
    assert (await client.delete(f"{API}/admin/categories/{catalog.child.id}", headers=super_h)).status_code == 409


async def test_empty_category_can_be_deleted(client, super_h):
    r = await client.post(f"{API}/admin/categories", json={"name": "Temp"}, headers=super_h)
    assert r.status_code == 201
    assert (await client.delete(f"{API}/admin/categories/{r.json()['id']}", headers=super_h)).status_code == 204


async def test_deactivating_a_parent_hides_the_whole_subtree(client, super_h, bot_h, catalog):
    r = await client.patch(f"{API}/admin/categories/{catalog.root.id}", json={"is_active": False}, headers=super_h)
    assert r.status_code == 200

    slugs = [c["slug"] for c in (await client.get(f"{API}/catalog/categories")).json()]
    assert catalog.root.slug not in slugs
    assert (await client.get(f"{API}/catalog/categories/{catalog.child.slug}")).status_code == 404
    assert (await client.get(f"{API}/catalog/products/{catalog.p5.id}")).status_code == 404

    await register_customer(client, bot_h)
    r = await client.post(f"{API}/bot/orders", headers=bot_h, json={
        "telegram_id": 1001,
        "items": [{"product_id": str(catalog.p5.id), "customer_input": {"phone_number": "0911000000"}}]})
    assert r.status_code == 422


async def test_product_with_order_history_cannot_be_deleted(client, super_h, bot_h, catalog):
    await register_customer(client, bot_h)
    await place_order(client, bot_h, catalog.p5.id)
    assert (await client.delete(f"{API}/admin/products/{catalog.p5.id}", headers=super_h)).status_code == 409
    # an unordered product can still be deleted
    assert (await client.delete(f"{API}/admin/products/{catalog.p10.id}", headers=super_h)).status_code == 204


async def test_public_listing_shows_products_and_hides_inactive_ones(client, super_h, catalog):
    r = await client.get(f"{API}/catalog/categories/{catalog.child.slug}")
    assert r.status_code == 200 and len(r.json()["products"]) == 2

    public_product = r.json()["products"][0]
    assert "available_quantity" in public_product
    assert "stock_quantity" not in public_product
    assert "reserved_quantity" not in public_product

    detail = await client.get(f"{API}/catalog/products/{catalog.p5.id}")
    assert detail.status_code == 200
    assert "available_quantity" in detail.json()
    assert "stock_quantity" not in detail.json()
    assert "reserved_quantity" not in detail.json()

    admin_list = await client.get(
        f"{API}/admin/products",
        headers=super_h,
    )
    assert admin_list.status_code == 200
    admin_product = next(
        p for p in admin_list.json()
        if p["id"] == str(catalog.p5.id)
    )
    assert admin_product["stock_quantity"] == 1000
    assert admin_product["reserved_quantity"] == 0
    assert admin_product["available_quantity"] == 1000

    await client.patch(f"{API}/admin/products/{catalog.p5.id}", json={"is_active": False}, headers=super_h)
    r = await client.get(f"{API}/catalog/categories/{catalog.child.slug}")
    assert [p["name"] for p in r.json()["products"]] == ["10 Birr Daily"]
    assert (await client.get(f"{API}/catalog/products/{catalog.p5.id}")).status_code == 404


async def test_admin_cannot_set_stock_quantity_to_null(client, super_h, catalog):
    response = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        json={"stock_quantity": None},
        headers=super_h,
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "stock_quantity cannot be null"


async def test_product_pricing_mode_cannot_change_with_cart_items(
    client, super_h, bot_h, catalog
):
    await register_customer(client, bot_h)
    added = await client.post(
        f"{API}/bot/cart/items",
        params={"telegram_id": 1001},
        headers=bot_h,
        json={
            "product_id": str(catalog.p5.id),
            "quantity": 1,
            "customer_input": {"phone_number": "0911000000"},
        },
    )
    assert added.status_code == 201, added.text

    response = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        headers=super_h,
        json={"pricing_mode": "mobile_card"},
    )
    assert response.status_code == 409
    assert "cart items or order history" in response.text


async def test_product_pricing_mode_cannot_change_with_order_history(
    client, super_h, bot_h, catalog
):
    await register_customer(client, bot_h)
    await place_order(client, bot_h, catalog.p5.id)

    response = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        headers=super_h,
        json={"pricing_mode": "mobile_card"},
    )
    assert response.status_code == 409
    assert "cart items or order history" in response.text


async def test_mobile_card_update_rejects_invalid_currency_or_cost(
    client, super_h, catalog
):
    wrong_currency = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        headers=super_h,
        json={"pricing_mode": "mobile_card", "currency": "USD"},
    )
    assert wrong_currency.status_code == 422
    assert wrong_currency.json()["detail"] == "Mobile Cards must use ETB"

    fixed_cost = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        headers=super_h,
        json={"pricing_mode": "mobile_card", "cost_price": "10.00"},
    )
    assert fixed_cost.status_code == 422
    assert fixed_cost.json()["detail"] == (
        "Mobile Cards do not use a fixed cost price"
    )


async def test_mobile_card_discount_and_stock_can_be_updated(
    client, super_h, catalog, db
):

    catalog.p5.pricing_mode = "mobile_card"
    catalog.p5.currency = "ETB"
    catalog.p5.cost_price = None
    await db.commit()

    response = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        headers=super_h,
        json={"discount_percent": "15.00", "stock_quantity": 1200},
    )
    assert response.status_code == 200, response.text
    assert response.json()["discount_percent"] == "15.00"
    assert response.json()["stock_quantity"] == 1200


async def _create_usdt_category(client, super_h):
    response = await client.post(
        f"{API}/admin/categories",
        headers=super_h,
        json={"name": "USDT", "slug": "usdt"},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _create_usdt_product(client, super_h, category_id):
    return await client.post(
        f"{API}/admin/products",
        headers=super_h,
        json={
            "category_id": category_id,
            "name": "USDT Balance",
            "pricing_mode": "usdt",
            "price": None,
            "cost_price": None,
            "currency": "ETB",
            "usdt_rate": "150.000000",
            "discount_percent": "0",
            "stock_quantity": "10.000000",
        },
    )


async def test_usdt_product_can_be_created_with_fractional_inventory(
    client, super_h
):
    category = await _create_usdt_category(client, super_h)
    response = await _create_usdt_product(client, super_h, category["id"])

    assert response.status_code == 201, response.text
    product = response.json()
    assert product["pricing_mode"] == "usdt"
    assert product["stock_quantity"] == "10.000000"
    assert product["available_quantity"] == "10.000000"


async def test_usdt_product_rejects_invalid_pricing(client, super_h):
    category = await _create_usdt_category(client, super_h)

    response = await client.post(
        f"{API}/admin/products",
        headers=super_h,
        json={
            "category_id": category["id"],
            "name": "Invalid USDT Product",
            "pricing_mode": "usdt",
            "price": None,
            "cost_price": None,
            "currency": "ETB",
            "usdt_rate": "150.000000",
            "discount_percent": "5.00",
            "stock_quantity": "10.000000",
        },
    )

    assert response.status_code == 422
    assert "USDT products cannot have product discounts" in response.text


async def test_usdt_product_update_preserves_six_decimal_inventory(
    client, super_h
):
    category = await _create_usdt_category(client, super_h)
    created = await _create_usdt_product(client, super_h, category["id"])
    assert created.status_code == 201, created.text

    response = await client.patch(
        f"{API}/admin/products/{created.json()['id']}",
        headers=super_h,
        json={"stock_quantity": "12.345678"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["stock_quantity"] == "12.345678"
    assert response.json()["available_quantity"] == "12.345678"


async def test_non_usdt_products_reject_fractional_stock(
    client, super_h, catalog
):
    fixed_create = await client.post(
        f"{API}/admin/products",
        headers=super_h,
        json={
            "category_id": str(catalog.child.id),
            "name": "Fractional Fixed Product",
            "price": "10.00",
            "cost_price": "5.00",
            "currency": "ETB",
            "stock_quantity": "12.500000",
        },
    )
    assert fixed_create.status_code == 422
    assert "stock quantities must be whole numbers" in fixed_create.text

    fixed_update = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        headers=super_h,
        json={"stock_quantity": "12.500000"},
    )
    assert fixed_update.status_code == 422
    assert "stock quantities must be whole numbers" in fixed_update.text

    mobile_update = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        headers=super_h,
        json={
            "pricing_mode": "mobile_card",
            "stock_quantity": "12.500000",
        },
    )
    assert mobile_update.status_code == 422
    assert "stock quantities must be whole numbers" in mobile_update.text


async def test_fractional_usdt_inventory_blocks_pricing_mode_change(
    client, super_h
):
    category = await _create_usdt_category(client, super_h)
    created = await _create_usdt_product(client, super_h, category["id"])
    assert created.status_code == 201, created.text
    product_id = created.json()["id"]

    fractional = await client.patch(
        f"{API}/admin/products/{product_id}",
        headers=super_h,
        json={"stock_quantity": "12.345678"},
    )
    assert fractional.status_code == 200, fractional.text

    # The PATCH deliberately omits stock_quantity. Validation must use
    # the existing fractional inventory and the requested effective mode.
    rejected_switch = await client.patch(
        f"{API}/admin/products/{product_id}",
        headers=super_h,
        json={
            "pricing_mode": "fixed",
            "price": "10.00",
            "cost_price": "5.00",
            "usdt_rate": None,
        },
    )
    assert rejected_switch.status_code == 422
    assert "stock quantities must be whole numbers" in rejected_switch.text

    whole_stock = await client.patch(
        f"{API}/admin/products/{product_id}",
        headers=super_h,
        json={"stock_quantity": "12"},
    )
    assert whole_stock.status_code == 200, whole_stock.text

    accepted_switch = await client.patch(
        f"{API}/admin/products/{product_id}",
        headers=super_h,
        json={
            "pricing_mode": "fixed",
            "price": "10.00",
            "cost_price": "5.00",
            "usdt_rate": None,
        },
    )
    assert accepted_switch.status_code == 200, accepted_switch.text
    assert accepted_switch.json()["pricing_mode"] == "fixed"
    assert accepted_switch.json()["stock_quantity"] == 12
