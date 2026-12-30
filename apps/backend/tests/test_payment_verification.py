import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, update

from app.core.config import settings
from app.models import Category, Customer, Order, Product
from app.models.banking import BankTransaction
from app.models.public_activity import PublicActivityOutbox
from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardClaimStatus,
    RewardTransaction,
    RewardTransactionType,
    RewardType,
)
from app.services.rewards import create_customer_claim
from tests.helpers import (
    API,
    claim,
    get_order,
    ingest,
    now_iso,
    pending_review,
    place_order,
    register_customer,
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
    payment_id = r.json()["payment"]["id"]

    r = await ingest(client, device_h, "TX-100001", "5.00")
    assert r.status_code == 200 and r.json()["status"] == "matched" and r.json()["duplicate"] is False
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"
    duplicate = await ingest(client, device_h, "TX-100001", "5.00")
    assert duplicate.status_code == 200 and duplicate.json()["duplicate"] is True
    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 999
    assert catalog.p5.reserved_quantity == 0
    assert catalog.p5.available_quantity == 999

    events = list(await db.scalars(
        select(PublicActivityOutbox).where(
            PublicActivityOutbox.event_key == f"payment_received:{payment_id}"
        )
    ))
    assert len(events) == 1
    payload = events[0].payload
    assert payload["event_type"] == "payment_received"
    assert payload["order_number"] == order["order_number"][:3] + "***" + order["order_number"][-2:]
    assert payload["product_names"] == [catalog.p5.name]
    assert payload["amount"] == "5.00"
    assert payload["currency"] == "ETB"
    assert "TX-100001" not in str(payload)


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


async def test_auto_verification_limit_is_inclusive_at_30000_etb(
    client, bot_h, device_h, db, catalog, monkeypatch
):
    monkeypatch.setattr(settings, "AUTO_VERIFY_MAX_AMOUNT", Decimal(30000))

    # Exactly 30,000 ETB: a matching payment should be automatically verified.
    catalog.p5.price = Decimal("30000.00")
    await db.commit()

    order_at_limit = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order_at_limit["order_number"], "LIMIT30000")
    result_at_limit = await ingest(client, device_h, "LIMIT30000", "30000.00")

    assert result_at_limit.status_code == 200
    assert result_at_limit.json()["status"] == "matched"
    assert (
        await get_order(client, bot_h, order_at_limit["order_number"])
    )["status"] == "paid"

    # One cent above 30,000 ETB: even a matching payment must go to review.
    catalog.p5.price = Decimal("30000.01")
    await db.commit()

    order_above_limit = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order_above_limit["order_number"], "LIMIT300001")
    result_above_limit = await ingest(
        client, device_h, "LIMIT300001", "30000.01"
    )

    assert result_above_limit.status_code == 200
    assert result_above_limit.json()["status"] == "review"
    assert (
        await get_order(client, bot_h, order_above_limit["order_number"])
    )["status"] == "payment_submitted"


# ------------------------------------------------------------- suspicious cases -> review
async def test_amount_mismatch_needs_review_then_manual_approval(client, bot_h, device_h, admin_h, super_h, db, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], "MISMATCH1")
    r = await ingest(client, device_h, "MISMATCH1", "4.00")
    assert r.json()["status"] == "review"

    [payment] = await pending_review(client, super_h)
    assert "Amount mismatch" in payment["review_reason"]
    payment_id = payment["id"]
    url = f"{API}/admin/payments/{payment_id}/approve"
    assert (await client.post(url, json={}, headers=admin_h)).status_code == 400  # note required
    r = await client.post(url, json={"note": "Customer confirmed short payment"}, headers=admin_h)
    assert r.status_code == 200
    assert r.json()["status"] == "verified" and r.json()["verification_method"] == "manual"
    assert r.json()["reviewed_by"] is not None
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"
    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 999
    assert catalog.p5.reserved_quantity == 0

    events = list(await db.scalars(
        select(PublicActivityOutbox).where(
            PublicActivityOutbox.event_key == f"payment_received:{payment_id}"
        )
    ))
    assert len(events) == 1
    payload = events[0].payload
    assert payload["event_type"] == "payment_received"
    assert payload["order_number"] == order["order_number"][:3] + "***" + order["order_number"][-2:]
    assert payload["product_names"] == [catalog.p5.name]
    assert payload["amount"] == "5.00"
    assert payload["currency"] == "ETB"
    assert "MISMATCH1" not in str(payload)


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


async def test_admin_completion_records_stable_completed_at(
    client, bot_h, device_h, super_h, db, catalog
):
    order_data = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order_data["order_number"], "COMPLETE001")
    await ingest(client, device_h, "COMPLETE001", "5.00")

    url = f"{API}/admin/orders/{order_data['order_number']}/status"

    response = await client.post(
        url, json={"status": "processing"}, headers=super_h
    )
    assert response.status_code == 200, response.text

    response = await client.post(
        url, json={"status": "completed"}, headers=super_h
    )
    assert response.status_code == 200, response.text

    order = await db.scalar(
        select(Order).where(Order.order_number == order_data["order_number"])
    )
    assert order.completed_at is not None
    completed_at = order.completed_at

    order.notes = "Edited after completion"
    await db.commit()
    await db.refresh(order)
    assert order.completed_at == completed_at


# ------------------------------------------------------------- admin decisions
async def test_reject_cancels_order_and_releases_inventory(client, bot_h, device_h, admin_h, super_h, db, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], "REJECTME01")
    await ingest(client, device_h, "REJECTME01", "4.00")
    [payment] = await pending_review(client, super_h)

    r = await client.post(f"{API}/admin/payments/{payment['id']}/reject", json={"reason": "Wrong amount"}, headers=admin_h)
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "cancelled"

    activity_rows = list(
        await db.scalars(
            select(PublicActivityOutbox).where(
                PublicActivityOutbox.event_key.in_(
                    [
                        f"payment_verification_failed:{payment['id']}",
                        f"order_cancelled:{order['id']}",
                    ]
                )
            )
        )
    )
    activities = {row.event_key: row for row in activity_rows}
    assert set(activities) == {
        f"payment_verification_failed:{payment['id']}",
        f"order_cancelled:{order['id']}",
    }

    for activity in activities.values():
        assert activity.payload["order_number"] == (
            order["order_number"][:3] + "***" + order["order_number"][-2:]
        )
        assert activity.payload["product_names"] == [catalog.p5.name]
        assert activity.payload["amount"] == "5.00"
        assert activity.payload["currency"] == "ETB"
        assert "REJECTME01" not in str(activity.payload)
        assert "Wrong amount" not in str(activity.payload)

    txs = (await client.get(f"{API}/admin/bank-transactions", params={"status": "unmatched"}, headers=admin_h)).json()
    assert [t["reference"] for t in txs] == ["REJECTME01"]  # evidence freed
    assert (await client.post(f"{API}/admin/payments/{payment['id']}/reject", json={"reason": "again"}, headers=admin_h)).status_code == 409
    assert await db.scalar(
        select(PublicActivityOutbox.id).where(
            PublicActivityOutbox.event_key.in_(
                [
                    f"payment_verification_failed:{payment['id']}",
                    f"order_cancelled:{order['id']}",
                ]
            )
        ).limit(1)
    ) is not None
    assert len(
        list(
            await db.scalars(
                select(PublicActivityOutbox).where(
                    PublicActivityOutbox.event_key.in_(
                        [
                            f"payment_verification_failed:{payment['id']}",
                            f"order_cancelled:{order['id']}",
                        ]
                    )
                )
            )
        )
    ) == 2

    # The rejected order cannot accept another claim.
    assert (await claim(client, bot_h, order["order_number"], "SECONDTRY1")).status_code == 409

    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 1000
    assert catalog.p5.reserved_quantity == 0
    assert catalog.p5.available_quantity == 1000


async def test_deleted_unmatched_transaction_cannot_auto_verify_a_claim(
    client, bot_h, device_h, admin_h, super_h, catalog, db
):
    r = await ingest(client, device_h, "IGNOREME01", "5.00")
    tx_id = r.json()["transaction_id"]
    url = f"{API}/admin/bank-transactions/{tx_id}/ignore"

    # Only Super Admin may permanently delete an unmatched transaction.
    assert (
        await client.post(
            url, json={"reason": "Unrelated deposit"}, headers=admin_h
        )
    ).status_code == 403

    r = await client.post(
        url, json={"reason": "Unrelated deposit"}, headers=super_h
    )
    assert r.status_code == 200
    assert r.json()["message"] == "Bank transaction permanently deleted"

    # The transaction row is gone; repeating the deletion returns 404.
    assert await db.scalar(
        select(BankTransaction.id).where(
            BankTransaction.reference == "IGNOREME01"
        )
    ) is None
    assert (
        await client.post(url, json={"reason": "again"}, headers=super_h)
    ).status_code == 404

    # Without the transaction, a later claim remains pending for verification.
    order = await place_order(client, bot_h, catalog.p5.id)
    r = await claim(client, bot_h, order["order_number"], "IGNOREME01")
    assert r.json()["payment"]["status"] == "pending"
    assert r.json()["payment"]["status"] != "verified"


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


async def test_duplicate_ingestion_enriches_missing_cbe_receipt_evidence(
    client, device_h, db
):
    from datetime import datetime
    from decimal import Decimal

    from sqlalchemy import select

    from app.core.security import hash_device_key
    from app.models import Device
    from app.schemas.payment import BankTransactionIn
    from app.services.payments import ingest_transaction

    first = await ingest(client, device_h, "CBE-ENRICH-01", "5.00", method="bank_transfer")
    assert first.status_code == 200
    assert first.json()["duplicate"] is False

    device = await db.scalar(
        select(Device).where(
            Device.key_hash == hash_device_key(device_h["X-Device-Key"])
        )
    )
    payload = BankTransactionIn(
        method="bank_transfer",
        reference="CBE-ENRICH-01",
        amount=Decimal("5.00"),
        currency="ETB",
        received_at=datetime.now(UTC),
        raw_message="retry with receipt evidence",
    )
    evidence = {
        "source_receipt_id": "v2-ReceiptEnrich123",
        "cbe_status": "COMPLETED",
        "cbe_verified": True,
        "cbe_credit_account_hint": "1**9029",
        "cbe_recipient_matches": True,
        "admin_note": None,
    }

    tx, duplicate = await ingest_transaction(
        db, device, payload, cbe_evidence=evidence
    )

    assert duplicate is True
    assert str(tx.id) == first.json()["transaction_id"]
    await db.refresh(tx)
    assert tx.source_receipt_id == evidence["source_receipt_id"]
    assert tx.cbe_status == "COMPLETED"
    assert tx.cbe_verified is True
    assert tx.cbe_recipient_matches is True


async def test_duplicate_ingestion_accepts_different_cbe_receipt_id_for_same_reference(
    client, device_h, db
):
    from datetime import datetime
    from decimal import Decimal

    from sqlalchemy import select

    from app.core.security import hash_device_key
    from app.models import Device
    from app.schemas.payment import BankTransactionIn
    from app.services.payments import ingest_transaction

    first = await ingest(client, device_h, "CBE-CONFLICT-01", "5.00", method="bank_transfer")
    assert first.status_code == 200

    device = await db.scalar(
        select(Device).where(
            Device.key_hash == hash_device_key(device_h["X-Device-Key"])
        )
    )
    payload = BankTransactionIn(
        method="bank_transfer",
        reference="CBE-CONFLICT-01",
        amount=Decimal("5.00"),
        currency="ETB",
        received_at=datetime.now(UTC),
        raw_message="retry with another receipt link",
    )
    first_evidence = {
        "source_receipt_id": "v2-ReceiptOriginal123",
        "cbe_status": "COMPLETED",
        "cbe_verified": True,
        "cbe_credit_account_hint": "1**9029",
        "cbe_recipient_matches": True,
        "admin_note": None,
    }

    tx, duplicate = await ingest_transaction(
        db, device, payload, cbe_evidence=first_evidence
    )
    assert duplicate is True
    await db.refresh(device)

    second_evidence = {
        **first_evidence,
        "source_receipt_id": "v2-DifferentReceipt456",
    }
    tx, duplicate = await ingest_transaction(
        db, device, payload, cbe_evidence=second_evidence
    )

    assert duplicate is True
    await db.refresh(tx)
    assert tx.source_receipt_id == "v2-ReceiptOriginal123"
    assert tx.reference == "CBE-CONFLICT-01"
    assert tx.cbe_status == "COMPLETED"
    assert tx.cbe_verified is True
    assert tx.cbe_recipient_matches is True


async def test_duplicate_ingestion_upgrades_same_pending_cbe_receipt_to_verified(
    client, device_h, db
):
    from datetime import datetime
    from decimal import Decimal

    from sqlalchemy import select

    from app.core.security import hash_device_key
    from app.models import Device
    from app.schemas.payment import BankTransactionIn
    from app.services.payments import ingest_transaction

    first = await ingest(client, device_h, "CBE-UPGRADE-01", "5.00", method="bank_transfer")
    assert first.status_code == 200

    device = await db.scalar(
        select(Device).where(
            Device.key_hash == hash_device_key(device_h["X-Device-Key"])
        )
    )
    payload = BankTransactionIn(
        method="bank_transfer",
        reference="CBE-UPGRADE-01",
        amount=Decimal("5.00"),
        currency="ETB",
        received_at=datetime.now(UTC),
        raw_message="CBE receipt retry",
    )

    pending_evidence = {
        "source_receipt_id": "v2-ReceiptUpgrade123",
        "cbe_status": "PENDING",
        "cbe_verified": False,
        "cbe_credit_account_hint": "1**9029",
        "cbe_recipient_matches": True,
        "admin_note": "CBE transaction status is PENDING",
    }
    tx, duplicate = await ingest_transaction(
        db, device, payload, cbe_evidence=pending_evidence
    )
    assert duplicate is True
    await db.refresh(tx)
    await db.refresh(device)

    completed_evidence = {
        **pending_evidence,
        "cbe_status": "COMPLETED",
        "cbe_verified": True,
        "admin_note": None,
    }
    tx, duplicate = await ingest_transaction(
        db, device, payload, cbe_evidence=completed_evidence
    )

    assert duplicate is True
    await db.refresh(tx)
    assert tx.source_receipt_id == "v2-ReceiptUpgrade123"
    assert tx.cbe_status == "COMPLETED"
    assert tx.cbe_verified is True
    assert tx.cbe_recipient_matches is True
    assert tx.admin_note is None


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


async def test_late_usdt_payment_approval_commits_fractional_inventory(
    client, bot_h, super_h, db
):
    category = Category(name="USDT", slug="usdt")
    product = Product(
        category=category,
        name="USDT Late Payment Test",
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

    amount = Decimal("1.234567")
    order_response = await client.post(
        f"{API}/bot/orders",
        headers=bot_h,
        json={
            "telegram_id": 1001,
            "items": [{
                "product_id": str(product.id),
                "quantity": 1,
                "usdt_amount": str(amount),
                "customer_input": {},
            }],
        },
    )
    assert order_response.status_code == 201, order_response.text
    order = order_response.json()
    assert Decimal(order["total_amount"]) == Decimal(186)

    await db.execute(
        update(Order)
        .where(Order.order_number == order["order_number"])
        .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    await db.commit()

    expired = await get_order(client, bot_h, order["order_number"])
    assert expired["status"] == "expired"

    claim_response = await claim(
        client, bot_h, order["order_number"], "LATEUSDT0001"
    )
    assert claim_response.status_code == 201, claim_response.text

    [payment] = await pending_review(client, super_h, status="pending")
    approval = await client.post(
        f"{API}/admin/payments/{payment['id']}/approve",
        json={"note": "Late USDT payment confirmed"},
        headers=super_h,
    )

    assert approval.status_code == 200, approval.text
    assert approval.json()["status"] == "verified"
    assert approval.json()["verification_method"] == "override"
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"

    await db.refresh(product)
    assert product.stock_quantity == Decimal("8.765433")
    assert product.reserved_quantity == Decimal("0.000000")
    assert product.available_quantity == Decimal("8.765433")


async def test_late_payment_approval_commits_inventory_when_stock_is_available(
    client, bot_h, super_h, db, catalog
):
    order = await place_order(client, bot_h, catalog.p5.id)

    await db.execute(
        update(Order)
        .where(Order.order_number == order["order_number"])
        .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    await db.commit()

    expired = await get_order(client, bot_h, order["order_number"])
    assert expired["status"] == "expired"

    # A customer may still submit a late claim, but it requires admin review.
    await claim(client, bot_h, order["order_number"], "LATEPAY0001")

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

    await db.execute(
        update(Order)
        .where(Order.order_number == late_order["order_number"])
        .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    await db.commit()

    expired = await get_order(client, bot_h, late_order["order_number"])
    assert expired["status"] == "expired"

    # Submit the claim after expiration so it enters the late-payment review path.
    await claim(client, bot_h, late_order["order_number"], "LATEPAY0002")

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




async def _create_discounted_order_for_late_payment(
    client, bot_h, db, catalog, campaign_name
):
    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 1001)
    )
    assert customer is not None

    now = datetime.now(UTC)
    campaign = RewardCampaign(
        name=campaign_name,
        campaign_type=CampaignType.DISCOUNT,
        reward_type=RewardType.FIXED_AMOUNT,
        reward_value=Decimal("2.00"),
        reward_cost=Decimal("2.00"),
        currency="ETB",
        minimum_paid_orders=0,
        referrals_required=3,
        budget_limit=Decimal("2.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=30),
        is_active=True,
    )
    db.add(campaign)
    await db.flush()

    reward_claim, reward_code = await create_customer_claim(
        db, campaign.id, customer.id
    )
    await db.commit()

    response = await client.post(
        f"{API}/bot/orders",
        headers=bot_h,
        json={
            "telegram_id": 1001,
            "items": [{
                "product_id": str(catalog.p5.id),
                "quantity": 1,
                "customer_input": {"phone_number": "0911000000"},
            }],
            "reward_code": reward_code,
        },
    )
    assert response.status_code == 201, response.text
    order = response.json()
    assert Decimal(str(order["discount_amount"])) == Decimal("2.00")
    assert Decimal(str(order["total_amount"])) == Decimal("3.00")

    await db.refresh(reward_claim)
    assert reward_claim.order_id is not None
    assert reward_claim.status == RewardClaimStatus.RESERVED
    return campaign, reward_claim, order


async def _expire_discounted_order(client, bot_h, db, order):
    await db.execute(
        update(Order)
        .where(Order.order_number == order["order_number"])
        .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    await db.commit()

    expired = await get_order(client, bot_h, order["order_number"])
    assert expired["status"] == "expired"
    return expired


async def test_expiring_discounted_order_releases_reward_budget(
    client, bot_h, db, catalog
):
    campaign, reward_claim, order = await _create_discounted_order_for_late_payment(
        client, bot_h, db, catalog, "Late expiry release test"
    )

    await _expire_discounted_order(client, bot_h, db, order)

    await db.refresh(campaign)
    await db.refresh(reward_claim)
    assert reward_claim.status == RewardClaimStatus.CANCELLED
    assert campaign.reserved_budget == Decimal("0.00")
    assert campaign.spent_budget == Decimal("0.00")

    release = await db.scalar(
        select(RewardTransaction).where(
            RewardTransaction.idempotency_key
            == f"claim:{reward_claim.id}:release"
        )
    )
    assert release is not None
    assert release.transaction_type == RewardTransactionType.RELEASE
    assert release.amount == Decimal("2.00")
    assert str(release.order_id) == order["id"]


async def test_late_payment_approval_restores_and_spends_discount_reservation(
    client, bot_h, super_h, db, catalog
):
    campaign, reward_claim, order = await _create_discounted_order_for_late_payment(
        client, bot_h, db, catalog, "Late approval discount test"
    )

    await _expire_discounted_order(client, bot_h, db, order)
    await db.refresh(campaign)
    await db.refresh(reward_claim)
    assert reward_claim.status == RewardClaimStatus.CANCELLED
    assert campaign.reserved_budget == Decimal("0.00")

    await claim(client, bot_h, order["order_number"], "LATE-DISCOUNT-01")
    [payment] = await pending_review(client, super_h, status="pending")

    response = await client.post(
        f"{API}/admin/payments/{payment['id']}/approve",
        json={"note": "Confirmed late payment"},
        headers=super_h,
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "verified"

    await db.refresh(campaign)
    await db.refresh(reward_claim)
    assert reward_claim.status == RewardClaimStatus.LATE_REDEEMED
    assert reward_claim.actual_cost == Decimal("2.00")
    assert campaign.reserved_budget == Decimal("0.00")
    assert campaign.spent_budget == Decimal("2.00")

    late_prefix = f"claim:{reward_claim.id}:late:{payment['id']}"
    late_reserve = await db.scalar(
        select(RewardTransaction).where(
            RewardTransaction.idempotency_key == f"{late_prefix}:reserve"
        )
    )
    late_spend = await db.scalar(
        select(RewardTransaction).where(
            RewardTransaction.idempotency_key == f"{late_prefix}:spend"
        )
    )
    original_release = await db.scalar(
        select(RewardTransaction).where(
            RewardTransaction.idempotency_key
            == f"claim:{reward_claim.id}:release"
        )
    )

    assert original_release is not None
    assert late_reserve is not None
    assert late_spend is not None
    assert late_reserve.transaction_type == RewardTransactionType.RESERVE
    assert late_spend.transaction_type == RewardTransactionType.SPEND
    assert late_reserve.amount == Decimal("2.00")
    assert late_spend.amount == Decimal("2.00")

    # The normal-order ledger key must not be used for a late redemption.
    normal_spend = await db.scalar(
        select(RewardTransaction).where(
            RewardTransaction.idempotency_key
            == f"claim:{reward_claim.id}:spend"
        )
    )
    assert normal_spend is None

    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"
    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 999
    assert catalog.p5.reserved_quantity == 0


async def test_late_payment_approval_rolls_back_when_reward_budget_is_unavailable(
    client, bot_h, super_h, db, catalog
):
    campaign, reward_claim, order = await _create_discounted_order_for_late_payment(
        client, bot_h, db, catalog, "Late approval exhausted budget test"
    )

    await _expire_discounted_order(client, bot_h, db, order)

    # Another campaign expense consumes the budget released at expiry.
    campaign.budget_limit = Decimal("0.00")
    await db.commit()

    await claim(client, bot_h, order["order_number"], "LATE-DISCOUNT-02")
    [payment] = await pending_review(client, super_h, status="pending")

    response = await client.post(
        f"{API}/admin/payments/{payment['id']}/approve",
        json={"note": "Confirmed late payment"},
        headers=super_h,
    )
    assert response.status_code == 409, response.text

    await db.refresh(campaign)
    await db.refresh(reward_claim)
    assert campaign.budget_limit == Decimal("0.00")
    assert campaign.reserved_budget == Decimal("0.00")
    assert campaign.spent_budget == Decimal("0.00")
    assert reward_claim.status == RewardClaimStatus.CANCELLED

    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "expired"
    [still_pending] = await pending_review(client, super_h, status="pending")
    assert still_pending["id"] == payment["id"]

    await db.refresh(catalog.p5)
    assert catalog.p5.stock_quantity == 1000
    assert catalog.p5.reserved_quantity == 0
    assert catalog.p5.available_quantity == 1000

    late_reserve = await db.scalar(
        select(RewardTransaction).where(
            RewardTransaction.idempotency_key
            == f"claim:{reward_claim.id}:late:{payment['id']}:reserve"
        )
    )
    assert late_reserve is None


async def test_rejecting_late_discounted_payment_does_not_release_budget_twice(
    client, bot_h, admin_h, super_h, db, catalog
):
    campaign, reward_claim, order = await _create_discounted_order_for_late_payment(
        client, bot_h, db, catalog, "Late rejection discount test"
    )

    await _expire_discounted_order(client, bot_h, db, order)
    await claim(client, bot_h, order["order_number"], "LATE-DISCOUNT-03")
    [payment] = await pending_review(client, super_h, status="pending")

    response = await client.post(
        f"{API}/admin/payments/{payment['id']}/reject",
        json={"reason": "Late payment could not be confirmed"},
        headers=admin_h,
    )
    assert response.status_code == 200, response.text

    await db.refresh(campaign)
    await db.refresh(reward_claim)
    assert reward_claim.status == RewardClaimStatus.CANCELLED
    assert campaign.reserved_budget == Decimal("0.00")
    assert campaign.spent_budget == Decimal("0.00")

    releases = list((await db.scalars(
        select(RewardTransaction).where(
            RewardTransaction.claim_id == reward_claim.id,
            RewardTransaction.transaction_type == RewardTransactionType.RELEASE,
        )
    )).all())
    assert len(releases) == 1
    assert releases[0].idempotency_key == f"claim:{reward_claim.id}:release"
    assert releases[0].amount == Decimal("2.00")


# ------------------------------------------------------------- CBE receipt safeguards
async def test_unverified_cbe_bank_transfer_needs_review_not_auto_verification(
    client, bot_h, device_h, super_h, catalog
):
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], "CBE-UNVERIFIED-1", method="bank_transfer")

    response = await ingest(
        client, device_h, "CBE-UNVERIFIED-1", "5.00", method="bank_transfer"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "review"
    [payment] = await pending_review(client, super_h)
    assert payment["status"] == "needs_review"
    assert "CBE receipt verification has not passed" in payment["review_reason"]
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "payment_submitted"


async def test_cbe_with_incomplete_recipient_evidence_requires_note_for_admin_approval(
    client, bot_h, device_h, admin_h, super_h, db, catalog
):
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], "CBE-UNKNOWN-1", method="bank_transfer")
    await ingest(client, device_h, "CBE-UNKNOWN-1", "5.00", method="bank_transfer")

    [payment] = await pending_review(client, super_h)
    tx = await db.scalar(
        select(BankTransaction).where(BankTransaction.reference == "CBE-UNKNOWN-1")
    )
    assert tx is not None
    tx.cbe_verified = False
    tx.cbe_recipient_matches = None
    await db.commit()

    url = f"{API}/admin/payments/{payment['id']}/approve"
    assert (await client.post(url, json={}, headers=admin_h)).status_code == 400

    response = await client.post(
        url,
        json={"note": "Receipt recipient could not be confirmed"},
        headers=admin_h,
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "verified"
    assert response.json()["verification_method"] == "manual"


async def test_confirmed_cbe_recipient_mismatch_requires_super_admin_override(
    client, bot_h, device_h, admin_h, super_h, db, catalog
):
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], "CBE-WRONG-1", method="bank_transfer")
    await ingest(client, device_h, "CBE-WRONG-1", "5.00", method="bank_transfer")

    [payment] = await pending_review(client, super_h)
    tx = await db.scalar(
        select(BankTransaction).where(BankTransaction.reference == "CBE-WRONG-1")
    )
    assert tx is not None
    tx.cbe_verified = False
    tx.cbe_recipient_matches = False
    await db.commit()

    url = f"{API}/admin/payments/{payment['id']}/approve"
    note = "Confirmed alternate recipient; exceptional approval"
    assert (
        await client.post(url, json={"note": note}, headers=admin_h)
    ).status_code == 403
    assert (await client.post(url, json={}, headers=super_h)).status_code == 400

    response = await client.post(url, json={"note": note}, headers=super_h)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "verified"
    assert response.json()["verification_method"] == "manual"


async def test_fully_verified_cbe_transfer_can_auto_verify(
    client, bot_h, device_h, db, catalog
):
    response = await ingest(
        client, device_h, "CBE-VERIFIED-1", "5.00", method="bank_transfer"
    )
    assert response.status_code == 200

    tx = await db.scalar(
        select(BankTransaction).where(BankTransaction.reference == "CBE-VERIFIED-1")
    )
    assert tx is not None
    tx.cbe_status = "COMPLETED"
    tx.cbe_verified = True
    tx.cbe_recipient_matches = True
    await db.commit()

    order = await place_order(client, bot_h, catalog.p5.id)
    claim_response = await claim(
        client, bot_h, order["order_number"], "CBE-VERIFIED-1", method="bank_transfer"
    )

    assert claim_response.status_code == 201
    assert claim_response.json()["payment"]["status"] == "verified"
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"

async def test_cross_method_transaction_approval_requires_super_admin_override(
    client, bot_h, device_h, admin_h, super_h, catalog
):
    order = await place_order(client, bot_h, catalog.p5.id)
    await ingest(client, device_h, "CROSS-METHOD-01", "5.00", method="telebirr")
    claim_response = await claim(
        client, bot_h, order["order_number"], "CROSS-METHOD-01", method="bank_transfer"
    )
    assert claim_response.status_code == 201
    assert claim_response.json()["payment"]["status"] == "needs_review"

    [payment] = await pending_review(client, super_h)
    url = f"{API}/admin/payments/{payment['id']}/approve"
    note = "Verified externally; cross-method exception"

    response = await client.post(url, json={"note": note}, headers=admin_h)
    assert response.status_code == 403

    response = await client.post(url, json={}, headers=super_h)
    assert response.status_code == 400

    response = await client.post(url, json={"note": note}, headers=super_h)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "verified"
    assert response.json()["verification_method"] == "override"

async def test_rejecting_discounted_order_releases_reward_reservation(
    client, bot_h, device_h, admin_h, super_h, db, catalog
):
    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 1001)
    )
    assert customer is not None

    now = datetime.now(UTC)
    campaign = RewardCampaign(
        name="Payment rejection discount test",
        campaign_type=CampaignType.DISCOUNT,
        reward_type=RewardType.FIXED_AMOUNT,
        reward_value=Decimal("2.00"),
        reward_cost=Decimal("2.00"),
        currency="ETB",
        minimum_paid_orders=0,
        referrals_required=3,
        budget_limit=Decimal("100.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=30),
        is_active=True,
    )
    db.add(campaign)
    await db.flush()

    reward_claim, reward_code = await create_customer_claim(
        db, campaign.id, customer.id
    )
    await db.commit()
    await db.refresh(campaign)
    assert campaign.reserved_budget == Decimal("2.00")

    response = await client.post(
        f"{API}/bot/orders",
        headers=bot_h,
        json={
            "telegram_id": 1001,
            "items": [{
                "product_id": str(catalog.p5.id),
                "quantity": 1,
                "customer_input": {"phone_number": "0911000000"},
            }],
            "reward_code": reward_code,
        },
    )
    assert response.status_code == 201, response.text
    order = response.json()
    assert Decimal(str(order["discount_amount"])) == Decimal("2.00")
    assert Decimal(str(order["total_amount"])) == Decimal("3.00")

    await db.refresh(reward_claim)
    assert reward_claim.order_id is not None
    assert reward_claim.status == RewardClaimStatus.RESERVED

    claim_response = await claim(
        client, bot_h, order["order_number"], "DISCOUNTREJECT1"
    )
    assert claim_response.status_code == 201, claim_response.text

    await ingest(client, device_h, "DISCOUNTREJECT1", "1.00")
    [payment] = await pending_review(client, super_h)

    rejection = await client.post(
        f"{API}/admin/payments/{payment['id']}/reject",
        json={"reason": "Incorrect payment amount"},
        headers=admin_h,
    )
    assert rejection.status_code == 200, rejection.text
    assert rejection.json()["status"] == "rejected"

    await db.refresh(reward_claim)
    await db.refresh(campaign)

    assert reward_claim.status == RewardClaimStatus.CANCELLED
    assert str(reward_claim.order_id) == order["id"]
    assert campaign.reserved_budget == Decimal("0.00")
    assert campaign.spent_budget == Decimal("0.00")

    await db.refresh(catalog.p5)
    assert catalog.p5.reserved_quantity == 0
    assert catalog.p5.available_quantity == catalog.p5.stock_quantity


async def test_ingested_transaction_automatically_credits_waiting_wallet_deposit(
    client, bot_h, device_h, db
):
    from sqlalchemy import select

    from app.models import (
        Customer,
        WalletAccount,
        WalletDeposit,
        WalletDepositStatus,
        WalletTransaction,
    )

    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 1001)
    )
    assert customer is not None

    deposit = WalletDeposit(
        customer_id=customer.id,
        amount=Decimal("75.00"),
        currency="ETB",
        method=__import__("app.models", fromlist=["PaymentMethod"]).PaymentMethod.TELEBIRR,
        claimed_reference="INGEST-WALLET-001",
    )
    db.add(deposit)
    await db.commit()

    result = await ingest(
        client, device_h, "INGEST-WALLET-001", "75.00"
    )
    assert result.status_code == 200
    assert result.json()["status"] == "matched"

    await db.refresh(deposit)
    wallet = await db.scalar(
        select(WalletAccount).where(
            WalletAccount.customer_id == customer.id,
            WalletAccount.currency == "ETB",
        )
    )
    entries = (await db.scalars(
        select(WalletTransaction).where(
            WalletTransaction.source_type == "wallet_deposit",
            WalletTransaction.source_id == deposit.id,
        )
    )).all()

    assert deposit.status == WalletDepositStatus.VERIFIED
    assert wallet is not None
    assert wallet.balance == Decimal("75.00")
    assert len(entries) == 1

    duplicate = await ingest(
        client, device_h, "INGEST-WALLET-001", "75.00"
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["duplicate"] is True

    await db.refresh(wallet)
    assert wallet.balance == Decimal("75.00")
    assert len(entries) == 1


async def test_cbe_evidence_upgrade_rechecks_linked_wallet_deposit(
    client, bot_h, device_h, db
):
    from sqlalchemy import select

    from app.core.security import hash_device_key
    from app.models import (
        BankTransaction,
        Customer,
        Device,
        PaymentMethod,
        WalletAccount,
        WalletDeposit,
        WalletDepositStatus,
        WalletTransaction,
    )
    from app.schemas.payment import BankTransactionIn
    from app.services.payments import ingest_transaction

    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 1001)
    )
    device = await db.scalar(
        select(Device).where(
            Device.key_hash == hash_device_key(device_h["X-Device-Key"])
        )
    )
    assert customer is not None
    assert device is not None
    customer_id = customer.id

    deposit = WalletDeposit(
        customer_id=customer_id,
        amount=Decimal("80.00"),
        currency="ETB",
        method=PaymentMethod.BANK_TRANSFER,
        claimed_reference="CBE-WALLET-UPGRADE-001",
    )
    db.add(deposit)
    await db.commit()

    first = await ingest(
        client,
        device_h,
        "CBE-WALLET-UPGRADE-001",
        "80.00",
        method="bank_transfer",
    )
    assert first.status_code == 200

    await db.refresh(deposit)
    tx = await db.scalar(
        select(BankTransaction).where(
            BankTransaction.reference == "CBE-WALLET-UPGRADE-001"
        )
    )
    assert deposit.status == WalletDepositStatus.NEEDS_REVIEW
    assert tx is not None
    assert tx.wallet_deposit_id == deposit.id

    payload = BankTransactionIn(
        method="bank_transfer",
        reference="CBE-WALLET-UPGRADE-001",
        amount=Decimal("80.00"),
        currency="ETB",
        received_at=datetime.now(UTC),
        raw_message="duplicate transaction with verified CBE receipt",
    )
    evidence = {
        "source_receipt_id": "wallet-upgrade-receipt-001",
        "cbe_status": "COMPLETED",
        "cbe_verified": True,
        "cbe_credit_account_hint": "1**9029",
        "cbe_recipient_matches": True,
        "admin_note": None,
    }

    enriched_tx, duplicate = await ingest_transaction(
        db,
        device,
        payload,
        cbe_evidence=evidence,
    )
    assert duplicate is True

    await db.refresh(deposit)
    await db.refresh(enriched_tx)

    wallet = await db.scalar(
        select(WalletAccount).where(
            WalletAccount.customer_id == customer_id,
            WalletAccount.currency == "ETB",
        )
    )
    entries = (await db.scalars(
        select(WalletTransaction).where(
            WalletTransaction.source_type == "wallet_deposit",
            WalletTransaction.source_id == deposit.id,
        )
    )).all()

    assert deposit.status == WalletDepositStatus.VERIFIED
    assert enriched_tx.wallet_deposit_id == deposit.id
    assert enriched_tx.status.value == "matched"
    assert enriched_tx.cbe_verified is True
    assert wallet is not None
    assert wallet.balance == Decimal("80.00")
    assert len(entries) == 1
