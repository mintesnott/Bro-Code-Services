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
