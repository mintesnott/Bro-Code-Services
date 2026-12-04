from datetime import UTC, datetime
from decimal import Decimal

import pytest_asyncio
from sqlalchemy import select

from app.models import BankTransaction, Device, PaymentMethod
from tests import sms_samples as S
from tests.helpers import (
    API,
    claim,
    get_order,
    pending_review,
    place_order,
    register_customer,
    sms,
)


@pytest_asyncio.fixture(autouse=True)
async def _customer(client, bot_h):
    await register_customer(client, bot_h)


async def test_wrong_method_claim_goes_to_review_when_the_sms_arrives(client, bot_h, device_h, admin_h, super_h, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    c = await claim(client, bot_h, order["order_number"], "TESTAB1234", method="telebirr")  # wrong method
    assert c.json()["payment"]["status"] == "pending"

    r = await sms(client, device_h, S.cbe_birr(amount="5.00", txn="TESTAB1234"), sender="CBEBirr")
    assert r.json()["transaction_status"] == "review"  # surfaced, not left unmatched

    [payment] = await pending_review(client, super_h)
    assert "method mismatch" in payment["review_reason"].lower()

    # Cross-method approval requires Super Admin override and an audit note.
    url = f"{API}/admin/payments/{payment['id']}/approve"
    note = "Verified externally; cross-method exception"

    ordinary_admin = await client.post(url, json={"note": note}, headers=admin_h)
    assert ordinary_admin.status_code == 403

    missing_note = await client.post(url, json={}, headers=super_h)
    assert missing_note.status_code == 400

    approved = await client.post(url, json={"note": note}, headers=super_h)
    assert approved.status_code == 200
    assert approved.json()["verification_method"] == "override"
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"


async def test_wrong_method_claim_made_after_the_sms_goes_straight_to_review(client, bot_h, device_h, super_h, catalog):
    await sms(client, device_h, S.cbe_birr(amount="5.00", txn="TESTAB1234"), sender="CBEBirr")
    order = await place_order(client, bot_h, catalog.p5.id)
    c = await claim(client, bot_h, order["order_number"], "TESTAB1234", method="telebirr")
    assert c.json()["payment"]["status"] == "needs_review"
    [payment] = await pending_review(client, super_h)
    assert "cbe_birr" in payment["review_reason"]


async def test_wrong_method_is_never_auto_verified_even_when_everything_else_matches(client, bot_h, device_h, catalog):
    await sms(client, device_h, S.cbe_birr(amount="5.00", txn="TESTAB1234"), sender="CBEBirr")
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], "TESTAB1234", method="telebirr")
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "payment_submitted"


async def test_rematch_resolves_a_stuck_pending_claim(client, bot_h, device_h, super_h, db, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    c = await claim(client, bot_h, order["order_number"], "STUCK00001", method="telebirr")
    assert c.json()["payment"]["status"] == "pending"

    # Evidence that arrived without triggering matching (simulates a record created before a fix).
    device_id = await db.scalar(select(Device.id))
    db.add(BankTransaction(
        device_id=device_id, method=PaymentMethod.TELEBIRR, reference="STUCK00001",
        amount=Decimal("5.00"), currency="ETB", received_at=datetime.now(UTC),
        raw_message="inserted without matching",
    ))
    await db.commit()

    r = await client.post(f"{API}/admin/payments/{c.json()['payment']['id']}/rematch", headers=super_h)
    assert r.status_code == 200 and r.json()["status"] == "verified"
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"


async def test_rematch_on_unknown_payment_is_404(client, super_h):
    r = await client.post(f"{API}/admin/payments/00000000-0000-0000-0000-000000000000/rematch", headers=super_h)
    assert r.status_code == 404
