from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest_asyncio
from sqlalchemy import update

from app.models import Order
from tests import sms_samples as S
from tests.helpers import API, claim, place_order, register_customer, sms


@pytest_asyncio.fixture(autouse=True)
async def _customer(client, bot_h):
    await register_customer(client, bot_h)


async def _cancel(client, bot_h, order_number):
    r = await client.post(f"{API}/bot/orders/{order_number}/cancel", params={"telegram_id": 1001}, headers=bot_h)
    assert r.status_code == 200, r.text


async def test_info_and_receiving_accounts(client, bot_h, super_h):
    r = await client.get(f"{API}/bot/info", headers=bot_h)
    assert r.status_code == 200 and "auto_verify_max_amount" in r.json() and r.json()["order_expiry_minutes"] > 0
    for label, active in (("Main", True), ("Old", False)):
        created = await client.post(
            f"{API}/admin/receiving-accounts", headers=super_h,
            json={"method": "telebirr", "label": label, "account_name": "T",
                  "account_number": "0900000000", "is_active": active},
        )
        assert created.status_code == 201
    r = await client.get(f"{API}/bot/receiving-accounts", headers=bot_h)
    assert [a["label"] for a in r.json()] == ["Main"]
    assert (await client.get(f"{API}/bot/info")).status_code == 401


async def test_my_orders_lists_only_mine_newest_first(client, bot_h, catalog):
    await register_customer(client, bot_h, 2002)
    first = await place_order(client, bot_h, catalog.p5.id)
    second = await place_order(client, bot_h, catalog.p10.id)
    await place_order(client, bot_h, catalog.p5.id, telegram_id=2002)
    r = await client.get(f"{API}/bot/orders", params={"telegram_id": 1001}, headers=bot_h)
    assert [o["order_number"] for o in r.json()] == [second["order_number"], first["order_number"]]
    assert (await client.get(f"{API}/bot/orders", params={"telegram_id": 999}, headers=bot_h)).status_code == 404


async def test_active_orders_cover_live_and_recently_finished_orders_only(client, bot_h, db, catalog):
    live = await place_order(client, bot_h, catalog.p5.id)
    finished = await place_order(client, bot_h, catalog.p5.id)
    old = await place_order(client, bot_h, catalog.p5.id)
    await _cancel(client, bot_h, finished["order_number"])
    await _cancel(client, bot_h, old["order_number"])
    await db.execute(
        update(Order).where(Order.order_number == old["order_number"])
        .values(updated_at=datetime.now(UTC) - timedelta(hours=1))
    )
    await db.commit()

    r = await client.get(f"{API}/bot/active-orders", headers=bot_h)
    items = {o["order_number"]: o for o in r.json()}
    assert live["order_number"] in items and finished["order_number"] in items
    assert old["order_number"] not in items
    assert items[live["order_number"]]["telegram_id"] == 1001
    assert items[live["order_number"]]["payment_status"] is None
    assert items[finished["order_number"]]["status"] == "cancelled"


async def test_active_orders_report_the_latest_payment_status(client, bot_h, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], "TRACK00001")
    items = {o["order_number"]: o for o in (await client.get(f"{API}/bot/active-orders", headers=bot_h)).json()}
    assert items[order["order_number"]]["payment_status"] == "pending"
    assert items[order["order_number"]]["status"] == "payment_submitted"


async def test_claim_from_pasted_text_extracts_the_reference(client, bot_h, device_h, catalog):
    await sms(client, device_h, S.cbe_birr(amount="5.00", txn="DJK12AB345C"), sender="CBEBirr")
    order = await place_order(client, bot_h, catalog.p5.id)
    r = await client.post(
        f"{API}/bot/orders/{order['order_number']}/payment", headers=bot_h,
        json={"telegram_id": 1001, "method": "cbe_birr",
              "pasted_text": "Dear X you sent 5.00 birr. Txn ID: DJK12AB345C thanks for using CBE Birr"},
    )
    assert r.status_code == 201 and r.json()["payment"]["status"] == "verified"


async def test_pasted_text_without_a_reference_is_a_clear_error(client, bot_h, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    r = await client.post(
        f"{API}/bot/orders/{order['order_number']}/payment", headers=bot_h,
        json={"telegram_id": 1001, "method": "telebirr", "pasted_text": "I paid, please check"},
    )
    assert r.status_code == 422 and r.json()["detail"]["code"] == "reference_not_found"


async def test_bank_transfer_text_without_a_reference_needs_account_and_name(client, bot_h, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    url = f"{API}/bot/orders/{order['order_number']}/payment"
    r = await client.post(url, headers=bot_h, json={"telegram_id": 1001, "method": "bank_transfer", "pasted_text": "paid"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "reference_not_found"

    r = await client.post(url, headers=bot_h, json={
        "telegram_id": 1001, "method": "bank_transfer", "pasted_text": "paid",
        "payer_account": "7537", "payer_name": "Abebe Tesfaye"})
    assert r.status_code == 201 and r.json()["payment"]["status"] == "pending"


async def test_category_by_id_for_the_bot(client, catalog):
    r = await client.get(f"{API}/catalog/category-by-id/{catalog.child.id}")
    assert r.status_code == 200
    assert len(r.json()["products"]) == 2 and r.json()["parent_id"] == str(catalog.root.id)
    assert (await client.get(f"{API}/catalog/category-by-id/{uuid4()}")).status_code == 404


async def test_profile_counts_orders_and_requires_registration(client, bot_h, catalog):
    await place_order(client, bot_h, catalog.p5.id)
    cancelled = await place_order(client, bot_h, catalog.p5.id)
    await _cancel(client, bot_h, cancelled["order_number"])
    r = await client.get(f"{API}/bot/profile", params={"telegram_id": 1001}, headers=bot_h)
    assert r.status_code == 200
    body = r.json()
    assert body["telegram_id"] == 1001 and body["orders_total"] == 2 and body["orders_completed"] == 0
    assert body["full_name"] and body["member_since"]
    assert "phone" in body
    assert (await client.get(f"{API}/bot/profile", params={"telegram_id": 999}, headers=bot_h)).status_code == 404


async def test_profile_crypto_addresses_can_be_saved_and_updated_independently(client, bot_h):
    bep20 = "0x" + "a" * 40
    polygon = "0x" + "b" * 40
    url = f"{API}/bot/profile/crypto-addresses"

    saved = await client.put(
        url, headers=bot_h,
        json={"telegram_id": 1001, "bep20_address": bep20, "polygon_address": polygon},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json() == {"bep20_address": bep20, "polygon_address": polygon}

    changed = "0x" + "c" * 40
    updated = await client.put(
        url, headers=bot_h,
        json={"telegram_id": 1001, "polygon_address": changed},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json() == {"bep20_address": bep20, "polygon_address": changed}

    profile = await client.get(
        f"{API}/bot/profile", params={"telegram_id": 1001}, headers=bot_h,
    )
    assert profile.status_code == 200
    assert profile.json()["bep20_address"] == bep20
    assert profile.json()["polygon_address"] == changed


async def test_profile_crypto_addresses_validate_format_and_customer(client, bot_h):
    url = f"{API}/bot/profile/crypto-addresses"
    invalid = await client.put(
        url, headers=bot_h,
        json={"telegram_id": 1001, "bep20_address": "not-an-address"},
    )
    assert invalid.status_code == 422

    missing_customer = await client.put(
        url, headers=bot_h,
        json={"telegram_id": 999, "bep20_address": "0x" + "d" * 40},
    )
    assert missing_customer.status_code == 404

    unauthenticated = await client.put(
        url, json={"telegram_id": 1001, "bep20_address": "0x" + "d" * 40},
    )
    assert unauthenticated.status_code == 401
