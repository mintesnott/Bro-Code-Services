from decimal import Decimal

import pytest
import pytest_asyncio

from app.core.config import settings
from tests import sms_samples as S
from tests.helpers import (
    API, claim, get_order, pending_review, place_order, register_customer, sms,
)


@pytest_asyncio.fixture(autouse=True)
async def _customer(client, bot_h):
    await register_customer(client, bot_h)


# ------------------------------------------------------------- reference mode (wallets)
async def test_cbe_birr_sms_then_claim_verifies(client, bot_h, device_h, catalog):
    r = await sms(client, device_h, S.cbe_birr(amount="5.00", txn="DJK12AB345C"), sender="CBEBirr")
    assert r.status_code == 200
    assert r.json()["status"] == "payment" and r.json()["transaction_status"] == "unmatched"

    order = await place_order(client, bot_h, catalog.p5.id)
    c = await claim(client, bot_h, order["order_number"], "DJK12AB345C", method="cbe_birr")
    assert c.json()["payment"]["status"] == "verified"
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"


async def test_customer_can_paste_a_receipt_link_instead_of_the_id(client, bot_h, device_h, catalog):
    await sms(client, device_h, S.cbe_birr(amount="5.00", txn="DJK12AB345C"), sender="CBEBirr")
    order = await place_order(client, bot_h, catalog.p5.id)
    link = "https://cbepay1.cbe.com.et/aureceipt?TID=DJK12AB345C&PH=0900000000"
    c = await claim(client, bot_h, order["order_number"], link, method="cbe_birr")
    assert c.json()["payment"]["status"] == "verified"


async def test_claim_then_telebirr_sms_verifies(client, bot_h, device_h, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    c = await claim(client, bot_h, order["order_number"], "DKX12ABC3D", method="telebirr")
    assert c.json()["payment"]["status"] == "pending"

    r = await sms(client, device_h, S.telebirr_received(amount="5.00", txn="DKX12ABC3D"), sender="127")
    assert r.json()["status"] == "payment" and r.json()["transaction_status"] == "matched"
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"


# ------------------------------------------------------------- what is NOT a payment
async def test_airtime_recharge_is_ignored_and_not_stored(client, device_h, super_h):
    r = await sms(client, device_h, S.telebirr_recharge(), sender="127")
    assert r.status_code == 200 and r.json()["status"] == "not_payment"
    assert r.json()["transaction_id"] is None

    assert (await client.get(f"{API}/admin/bank-transactions", headers=super_h)).json() == []
    [msg] = (await client.get(f"{API}/admin/device-messages", headers=super_h)).json()
    assert msg["status"] == "not_payment" and msg["body"] is None  # no text kept


async def test_unrecognized_messages_are_stored_with_numbers_redacted(client, device_h, super_h):
    r = await sms(client, device_h, S.OTP)
    assert r.json()["status"] == "unrecognized"
    [msg] = (await client.get(f"{API}/admin/device-messages", headers=super_h)).json()
    assert "482913" not in msg["body"] and "[#]" in msg["body"]


async def test_unreadable_credit_is_flagged_failed_and_creates_no_transaction(client, device_h, super_h):
    r = await sms(client, device_h, "You have received ETB 5.00 from someone. Thanks for Banking with CBE.")
    assert r.json()["status"] == "failed"
    assert (await client.get(f"{API}/admin/bank-transactions", headers=super_h)).json() == []
    failed = (await client.get(f"{API}/admin/device-messages", params={"status": "failed"}, headers=super_h)).json()
    assert len(failed) == 1 and failed[0]["body"] is not None  # kept so an admin can read it


async def test_duplicate_sms_is_idempotent(client, device_h, super_h):
    body, when = S.cbe_birr(amount="5.00", txn="DJK12AB345C"), "2026-11-11T20:53:00+03:00"
    first = (await sms(client, device_h, body, sender="CBEBirr", received_at=when)).json()
    second = (await sms(client, device_h, body, sender="CBEBirr", received_at=when)).json()
    assert first["duplicate"] is False and second["duplicate"] is True
    assert first["transaction_id"] == second["transaction_id"]
    assert len((await client.get(f"{API}/admin/bank-transactions", headers=super_h)).json()) == 1


async def test_sender_allowlist_rejects_and_stores_nothing(client, device_h, super_h, monkeypatch):
    monkeypatch.setattr(settings, "SMS_ALLOWED_SENDERS", "CBE,127")
    assert (await sms(client, device_h, S.cbe_bank(), sender="SCAMMER")).status_code == 403
    assert (await sms(client, device_h, S.cbe_bank(), sender="cbe")).status_code == 200  # case-insensitive
    assert len((await client.get(f"{API}/admin/device-messages", headers=super_h)).json()) == 1


async def test_sms_endpoint_requires_a_device_key(client):
    r = await client.post(f"{API}/device/sms", json={"body": "x", "received_at": "2026-11-11T10:00:00+03:00"})
    assert r.status_code == 401


# ------------------------------------------------------------- auto-verify cap
async def test_large_payments_always_go_to_review(client, bot_h, device_h, super_h, catalog, monkeypatch):
    monkeypatch.setattr(settings, "AUTO_VERIFY_MAX_AMOUNT", Decimal("5"))
    await sms(client, device_h, S.cbe_birr(amount="10.00", txn="DJK99AB999C"), sender="CBEBirr")
    order = await place_order(client, bot_h, catalog.p10.id)
    c = await claim(client, bot_h, order["order_number"], "DJK99AB999C", method="cbe_birr")
    assert c.json()["payment"]["status"] == "needs_review"
    [payment] = await pending_review(client, super_h)
    assert "limit" in payment["review_reason"]


# ------------------------------------------------------------- identity mode (CBE bank, no id in the SMS)
async def test_bank_transfer_verified_by_account_tail_and_name(client, bot_h, device_h, catalog):
    r = await sms(client, device_h, S.cbe_bank(amount="5.00", account="1**7537", name="Abebe Kebede Tesfaye"))
    assert r.json()["status"] == "payment"

    order = await place_order(client, bot_h, catalog.p5.id)
    c = await claim(client, bot_h, order["order_number"], method="bank_transfer",
                    payer_account="0007537", payer_name="Abebe Tesfaye")
    assert c.status_code == 201 and c.json()["payment"]["status"] == "verified"
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"


async def test_bank_transfer_claim_first_then_sms(client, bot_h, device_h, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    c = await claim(client, bot_h, order["order_number"], method="bank_transfer",
                    payer_account="7537", payer_name="Abebe Tesfaye")
    assert c.json()["payment"]["status"] == "pending"

    r = await sms(client, device_h, S.cbe_bank(amount="5.00", account="1**7537", name="Abebe Kebede Tesfaye"))
    assert r.json()["transaction_status"] == "matched"
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"


async def test_bank_transfer_with_wrong_account_tail_or_name_stays_pending(client, bot_h, device_h, catalog):
    await sms(client, device_h, S.cbe_bank(amount="5.00", account="1**7537", name="Abebe Kebede Tesfaye"))

    wrong_tail = await place_order(client, bot_h, catalog.p5.id)
    c = await claim(client, bot_h, wrong_tail["order_number"], method="bank_transfer",
                    payer_account="1234", payer_name="Abebe Tesfaye")
    assert c.json()["payment"]["status"] == "pending"

    wrong_name = await place_order(client, bot_h, catalog.p5.id)
    c = await claim(client, bot_h, wrong_name["order_number"], method="bank_transfer",
                    payer_account="7537", payer_name="Yonas Yirga")
    assert c.json()["payment"]["status"] == "pending"


async def test_two_matching_bank_transactions_need_an_admin_to_choose(client, bot_h, device_h, super_h, catalog):
    for token in ("aaaaBBBB1111cccc2222", "ddddEEEE3333ffff4444"):
        await sms(client, device_h, S.cbe_bank(amount="5.00", account="1**7537",
                                               name="Abebe Kebede Tesfaye", token=token))
    order = await place_order(client, bot_h, catalog.p5.id)
    c = await claim(client, bot_h, order["order_number"], method="bank_transfer",
                    payer_account="7537", payer_name="Abebe Tesfaye")
    assert c.json()["payment"]["status"] == "needs_review"
    [payment] = await pending_review(client, super_h)
    assert "2 bank transactions match" in payment["review_reason"]


async def test_one_bank_transaction_cannot_pay_two_orders(client, bot_h, device_h, catalog):
    await sms(client, device_h, S.cbe_bank(amount="5.00", account="1**7537", name="Abebe Kebede Tesfaye"))
    first = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, first["order_number"], method="bank_transfer",
                payer_account="7537", payer_name="Abebe Tesfaye")

    second = await place_order(client, bot_h, catalog.p5.id)
    c = await claim(client, bot_h, second["order_number"], method="bank_transfer",
                    payer_account="7537", payer_name="Abebe Tesfaye")
    assert c.json()["payment"]["status"] == "pending"  # the only matching transaction is already used


async def test_bank_transfer_can_also_use_a_reference(client, bot_h, device_h, catalog):
    await sms(client, device_h, S.cbe_bank(amount="5.00", token="aBcD1234eFgH5678iJkL"))
    order = await place_order(client, bot_h, catalog.p5.id)
    link = "https://mbreciept.cbe.com.et/v2-aBcD1234eFgH5678iJkL"
    c = await claim(client, bot_h, order["order_number"], link, method="bank_transfer")
    assert c.json()["payment"]["status"] == "verified"


# ------------------------------------------------------------- claim validation
async def test_claim_identification_rules(client, bot_h, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    n = order["order_number"]
    # wallets always need a reference
    assert (await claim(client, bot_h, n, method="telebirr")).status_code == 422
    assert (await claim(client, bot_h, n, method="cbe_birr", payer_account="7537", payer_name="Abebe")).status_code == 422
    # a bank transfer without a reference needs BOTH the account digits and the name
    assert (await claim(client, bot_h, n, method="bank_transfer")).status_code == 422
    assert (await claim(client, bot_h, n, method="bank_transfer", payer_account="7537")).status_code == 422
    assert (await claim(client, bot_h, n, method="bank_transfer", payer_name="Abebe Tesfaye")).status_code == 422
    assert (await claim(client, bot_h, n, method="bank_transfer", payer_account="12", payer_name="Abebe")).status_code == 422
