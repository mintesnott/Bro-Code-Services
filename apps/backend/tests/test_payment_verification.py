import asyncio

import pytest
from datetime import datetime, timedelta, timezone

from sqlalchemy import update
from app.models import Order

from tests.helpers import (
    API, claim, get_order, ingest, now_iso, pending_review, place_order, register_customer,
)


@pytest.fixture(autouse=True)
async def _customer(client, bot_h):
    await register_customer(client, bot_h)


# ------------------------------------------------------------- happy paths
async def test_claim_then_notification_verifies_and_pays(client, bot_h, device_h, db, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    r = await claim(client, bot_h, order["order_number"], "TX-100001")
    assert r.status_code == 201 and r.json()["payment"]["status"] == "pending"
    assert r.json()["order_status"] == "payment_submitted"

    r = await ingest(client, device_h, "TX-100001", "5.00")
    assert r.status_code == 200 and r.json()["status"] == "matched" and r.json()["duplicate"] is False
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"
    duplicate = await ingest(client, device_h, "TX-100001", "5.00")
    assert duplicate.status_code == 200 and duplicate.json()["duplicate"] is True
    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 999
    assert catalog.p5.reserved_quantity == 0
    assert catalog.p5.available_quantity == 999


async def test_notification_then_claim_verifies_immediately(client, bot_h, device_h, db, catalog):
    r = await ingest(client, device_h, "EARLYBIRD1", "10.00")
    assert r.json()["status"] == "unmatched"
    order = await place_order(client, bot_h, catalog.p10.id)
    r = await claim(client, bot_h, order["order_number"], "earlybird1")  # case/whitespace-insensitive
    assert r.json()["payment"]["status"] == "verified"
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"
    await db.refresh(catalog.p10)
    assert catalog.p10.stock_quantity == 999
    assert catalog.p10.reserved_quantity == 0


# ------------------------------------------------------------- suspicious cases -> review
async def test_amount_mismatch_needs_review_then_manual_approval(client, bot_h, device_h, admin_h, super_h, db, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], "MISMATCH1")
    r = await ingest(client, device_h, "MISMATCH1", "4.00")
    assert r.json()["status"] == "review"

    [payment] = await pending_review(client, super_h)
    assert "Amount mismatch" in payment["review_reason"]
    url = f"{API}/admin/payments/{payment['id']}/approve"
    assert (await client.post(url, json={}, headers=admin_h)).status_code == 400  # note required
    r = await client.post(url, json={"note": "Customer confirmed short payment"}, headers=admin_h)
    assert r.status_code == 200
    assert r.json()["status"] == "verified" and r.json()["verification_method"] == "manual"
    assert r.json()["reviewed_by"] is not None
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"
    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 999
    assert catalog.p5.reserved_quantity == 0


async def test_currency_mismatch_needs_review(client, bot_h, device_h, super_h, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], "CURRENCY01")
    await ingest(client, device_h, "CURRENCY01", "5.00", currency="USD")
    [payment] = await pending_review(client, super_h)
    assert "Amount mismatch" in payment["review_reason"]


async def test_transaction_older_than_order_needs_review(client, bot_h, device_h, super_h, catalog):
    await ingest(client, device_h, "OLDTX0001", "5.00", received_at=now_iso(-120))
    order = await place_order(client, bot_h, catalog.p5.id)
    r = await claim(client, bot_h, order["order_number"], "OLDTX0001")
    assert r.json()["payment"]["status"] == "needs_review"
    [payment] = await pending_review(client, super_h)
    assert "before the order was created" in payment["review_reason"]


async def test_reused_reference_is_not_verified_twice(client, bot_h, device_h, super_h, catalog):
    first = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, first["order_number"], "REUSED001")
    await ingest(client, device_h, "REUSED001", "5.00")

    second = await place_order(client, bot_h, catalog.p5.id)
    r = await claim(client, bot_h, second["order_number"], "REUSED001")
    assert r.json()["payment"]["status"] == "needs_review"
    assert (await get_order(client, bot_h, second["order_number"]))["status"] == "payment_submitted"
    [payment] = await pending_review(client, super_h)
    assert "already linked" in payment["review_reason"]


async def test_payment_to_wrong_receiving_account_needs_review(client, bot_h, super_h, make_device, catalog):
    accounts = []
    for label in ("A", "B"):
        r = await client.post(f"{API}/admin/receiving-accounts", headers=super_h, json={
            "method": "telebirr", "label": label, "account_name": "T", "account_number": "0900000000"})
        accounts.append(r.json()["id"])
    phone_on_a = await make_device(receiving_account_id=accounts[0])

    wrong = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, wrong["order_number"], "ACCTB0001", receiving_account_id=accounts[1])
    await ingest(client, phone_on_a, "ACCTB0001", "5.00")
    [payment] = await pending_review(client, super_h)
    assert "different receiving account" in payment["review_reason"]

    right = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, right["order_number"], "ACCTA0001", receiving_account_id=accounts[0])
    await ingest(client, phone_on_a, "ACCTA0001", "5.00")
    assert (await get_order(client, bot_h, right["order_number"]))["status"] == "paid"


# ------------------------------------------------------------- claim rules
async def test_second_claim_on_same_order_is_rejected(client, bot_h, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    assert (await claim(client, bot_h, order["order_number"], "FIRSTCLAIM")).status_code == 201
    assert (await claim(client, bot_h, order["order_number"], "SECONDCLAIM")).status_code == 409


async def test_claim_cannot_name_inactive_or_wrong_method_account(client, bot_h, super_h, catalog):
    r = await client.post(f"{API}/admin/receiving-accounts", headers=super_h, json={
        "method": "cbe_birr", "label": "CBE", "account_name": "T", "account_number": "1"})
    order = await place_order(client, bot_h, catalog.p5.id)
    r = await claim(client, bot_h, order["order_number"], "WRONGMETH1", method="telebirr", receiving_account_id=r.json()["id"])
    assert r.status_code == 422


async def test_admin_cannot_cancel_order_with_open_claim(client, bot_h, admin_h, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], "OPENCLAIM1")
    r = await client.post(f"{API}/admin/orders/{order['order_number']}/status", json={"status": "cancelled"}, headers=admin_h)
    assert r.status_code == 409


# ------------------------------------------------------------- admin decisions
async def test_reject_releases_evidence_and_lets_customer_retry(client, bot_h, device_h, admin_h, super_h, db, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], "REJECTME01")
    await ingest(client, device_h, "REJECTME01", "4.00")
    [payment] = await pending_review(client, super_h)

    r = await client.post(f"{API}/admin/payments/{payment['id']}/reject", json={"reason": "Wrong amount"}, headers=admin_h)
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "pending_payment"

    txs = (await client.get(f"{API}/admin/bank-transactions", params={"status": "unmatched"}, headers=admin_h)).json()
    assert [t["reference"] for t in txs] == ["REJECTME01"]  # evidence freed
    assert (await client.post(f"{API}/admin/payments/{payment['id']}/reject", json={"reason": "again"}, headers=admin_h)).status_code == 409
    assert (await claim(client, bot_h, order["order_number"], "SECONDTRY1")).status_code == 201
    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 1000
    assert catalog.p5.reserved_quantity == 1
    assert catalog.p5.available_quantity == 999


async def test_ignored_transaction_cannot_auto_verify_a_claim(client, bot_h, device_h, admin_h, super_h, catalog):
    r = await ingest(client, device_h, "IGNOREME01", "5.00")
    tx_id = r.json()["transaction_id"]
    url = f"{API}/admin/bank-transactions/{tx_id}/ignore"
    r = await client.post(url, json={"reason": "Unrelated deposit"}, headers=super_h)
    assert r.status_code == 200 and r.json()["status"] == "ignored"
    assert (await client.post(url, json={"reason": "again"}, headers=super_h)).status_code == 409

    order = await place_order(client, bot_h, catalog.p5.id)
    r = await claim(client, bot_h, order["order_number"], "IGNOREME01")
    assert r.json()["payment"]["status"] == "needs_review"
    [payment] = await pending_review(client, super_h)
    assert "dismissed" in payment["review_reason"]


async def test_override_without_evidence_is_super_admin_only_and_needs_a_note(client, bot_h, admin_h, super_h, db, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], "NOEVIDENCE")
    [payment] = await pending_review(client, super_h, status="pending")
    url = f"{API}/admin/payments/{payment['id']}/approve"

    assert (await client.post(url, json={"note": "Paid in cash at shop"}, headers=admin_h)).status_code == 403
    assert (await client.post(url, json={}, headers=super_h)).status_code == 400
    r = await client.post(url, json={"note": "Paid in cash at shop"}, headers=super_h)
    assert r.status_code == 200 and r.json()["verification_method"] == "override"
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"
    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 999
    assert catalog.p5.reserved_quantity == 0


async def test_admin_can_link_an_unmatched_transaction_to_a_mistyped_claim(client, bot_h, device_h, admin_h, super_h, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], "TYPO-REF-1")
    tx = (await ingest(client, device_h, "REAL-REF-1", "5.00")).json()
    [payment] = await pending_review(client, super_h, status="pending")

    r = await client.post(f"{API}/admin/payments/{payment['id']}/approve",
                          json={"bank_transaction_id": tx["transaction_id"]}, headers=admin_h)
    assert r.status_code == 200 and r.json()["verification_method"] == "manual"
    admin_txs = (await client.get(
        f"{API}/admin/bank-transactions",
        params={"status": "matched"},
        headers=admin_h,
    )).json()
    assert admin_txs == []  # The order was assigned to another Admin.

    super_txs = (await client.get(
        f"{API}/admin/bank-transactions",
        params={"status": "matched"},
        headers=super_h,
    )).json()
    assert [t["reference"] for t in super_txs] == ["REAL-REF-1"]


# ------------------------------------------------------------- ingestion
async def test_duplicate_ingestion_is_idempotent(client, device_h):
    first = (await ingest(client, device_h, "DUPLICATE1", "5.00")).json()
    second = (await ingest(client, device_h, "DUPLICATE1", "5.00")).json()
    assert first["duplicate"] is False and second["duplicate"] is True
    assert first["transaction_id"] == second["transaction_id"]


async def test_same_reference_with_different_amount_or_currency_conflicts(client, device_h):
    await ingest(client, device_h, "CONFLICT01", "5.00")
    assert (await ingest(client, device_h, "CONFLICT01", "6.00")).status_code == 409
    assert (await ingest(client, device_h, "CONFLICT01", "5.00", currency="USD")).status_code == 409


async def test_naive_timestamp_is_rejected(client, device_h):
    r = await client.post(f"{API}/device/transactions", headers=device_h, json={
        "method": "telebirr", "reference": "NOTZ00001", "amount": "5.00",
        "received_at": "2026-11-05T14:30:00", "raw_message": "x"})
    assert r.status_code == 422


# ------------------------------------------------------------- devices
async def test_device_key_lifecycle(client, super_h):
    created = (await client.post(f"{API}/admin/devices", json={"name": "phone"}, headers=super_h)).json()
    old_key, device_id = created["api_key"], created["id"]
    hb = lambda key: client.post(f"{API}/device/heartbeat", headers={"X-Device-Key": key})

    assert (await hb(old_key)).status_code == 204
    rotated = (await client.post(f"{API}/admin/devices/{device_id}/rotate-key", headers=super_h)).json()
    assert rotated["api_key"] != old_key
    assert (await hb(old_key)).status_code == 401      # old key dead
    assert (await hb(rotated["api_key"])).status_code == 204

    await client.patch(f"{API}/admin/devices/{device_id}", json={"is_active": False}, headers=super_h)
    assert (await hb(rotated["api_key"])).status_code == 401  # revoked
    assert (await client.post(f"{API}/device/heartbeat")).status_code == 401  # no key at all


# ------------------------------------------------------------- concurrency
async def test_concurrent_duplicate_ingestion_from_two_devices(client, make_device):
    d1, d2 = await make_device(), await make_device()
    results = await asyncio.gather(ingest(client, d1, "RACE-DUP-1", "5.00"), ingest(client, d2, "RACE-DUP-1", "5.00"))
    assert all(r.status_code == 200 for r in results)
    assert sorted(r.json()["duplicate"] for r in results) == [False, True]
    assert len({r.json()["transaction_id"] for r in results}) == 1


@pytest.mark.parametrize("attempt", range(10))
async def test_claim_and_notification_arriving_simultaneously(attempt, client, bot_h, device_h, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    ref = f"RACE{attempt:05d}"
    c, i = await asyncio.gather(claim(client, bot_h, order["order_number"], ref), ingest(client, device_h, ref, "5.00"))
    assert c.status_code == 201 and i.status_code == 200
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"


async def test_two_orders_claiming_one_transaction_simultaneously(client, bot_h, device_h, catalog):
    await ingest(client, device_h, "ONEPAYMENT", "5.00")
    a = await place_order(client, bot_h, catalog.p5.id)
    b = await place_order(client, bot_h, catalog.p5.id)
    results = await asyncio.gather(
        claim(client, bot_h, a["order_number"], "ONEPAYMENT"),
        claim(client, bot_h, b["order_number"], "ONEPAYMENT"),
    )
    assert all(r.status_code == 201 for r in results)
    assert sorted(r.json()["payment"]["status"] for r in results) == ["needs_review", "verified"]


async def test_late_payment_approval_commits_inventory_when_stock_is_available(
    client, bot_h, super_h, db, catalog
):
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], "LATEPAY0001")

    await db.execute(
        update(Order)
        .where(Order.order_number == order["order_number"])
        .values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))
    )
    await db.commit()

    expired = await get_order(client, bot_h, order["order_number"])
    assert expired["status"] == "expired"

    [payment] = await pending_review(client, super_h, status="pending")
    r = await client.post(
        f"{API}/admin/payments/{payment['id']}/approve",
        json={"note": "Late payment confirmed"},
        headers=super_h,
    )

    assert r.status_code == 200
    assert r.json()["status"] == "verified"
    assert r.json()["verification_method"] == "override"
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"

    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 999
    assert catalog.p5.reserved_quantity == 0
    assert catalog.p5.available_quantity == 999


async def test_late_payment_approval_is_blocked_when_stock_is_exhausted(
    client, bot_h, super_h, db, catalog
):
    r = await client.patch(
        f"{API}/admin/products/{catalog.p5.id}",
        json={"stock_quantity": 1},
        headers=super_h,
    )
    assert r.status_code == 200

    late_order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, late_order["order_number"], "LATEPAY0002")

    await db.execute(
        update(Order)
        .where(Order.order_number == late_order["order_number"])
        .values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1))
    )
    await db.commit()

    expired = await get_order(client, bot_h, late_order["order_number"])
    assert expired["status"] == "expired"

    [payment] = await pending_review(client, super_h, status="pending")

    replacement_order = await place_order(client, bot_h, catalog.p5.id)
    assert replacement_order["status"] == "pending_payment"

    r = await client.post(
        f"{API}/admin/payments/{payment['id']}/approve",
        json={"note": "Late payment confirmed"},
        headers=super_h,
    )
    assert r.status_code == 409

    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 1
    assert catalog.p5.reserved_quantity == 1
    assert catalog.p5.available_quantity == 0

    assert (await get_order(client, bot_h, late_order["order_number"]))["status"] == "expired"
    assert (await get_order(client, bot_h, replacement_order["order_number"]))["status"] == "pending_payment"

    [still_pending] = await pending_review(client, super_h, status="pending")
    assert still_pending["id"] == payment["id"]
