import hashlib
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
import pytest_asyncio
from app.core.config import settings
from app.models import Payment, PaymentMethod, ReceivingAccount
from app.models.public_activity import PublicActivityOutbox
from app.services.cbe_receipts import CBEReceipt
from sqlalchemy import select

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


@pytest_asyncio.fixture
async def device_h(db, make_device):
    account = ReceivingAccount(
        method=PaymentMethod.BANK_TRANSFER,
        label="Test CBE account",
        account_name="Test Owner",
        account_number="19029",
        instructions="Test only",
        is_active=True,
    )
    db.add(account)
    await db.commit()
    return await make_device(receiving_account_id=account.id)


@pytest.fixture(autouse=True)
def mock_cbe_receipt_lookup(monkeypatch):
    async def fake_fetch(receipt_id):
        token = receipt_id.rsplit("/", 1)[-1]
        transaction_id = "FT" + hashlib.sha256(token.encode()).hexdigest()[:16].upper()
        return CBEReceipt(
            receipt_id=token,
            transaction_id=transaction_id,
            status="COMPLETED",
            amount_credited=Decimal("5.00"),
            currency="ETB",
            debit_account="1**7537",
            credit_account="1**9029",
            debit_account_holder="Abebe Kebede Tesfaye",
            credit_account_holder="Test Owner",
            occurred_at=datetime.now(UTC),
        )

    monkeypatch.setattr(
        "app.services.sms_ingest.fetch_cbe_receipt",
        fake_fetch,
    )
    monkeypatch.setattr(
        "app.api.routes.bot.fetch_cbe_receipt",
        fake_fetch,
    )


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


async def test_customer_can_paste_a_cbe_bank_receipt_link_without_device_sms(
    client, bot_h, device_h, db, catalog
):
    token = "aBcD1234eFgH5678iJkL"
    receipt_id = f"v2-{token}"
    transaction_id = "FT" + hashlib.sha256(receipt_id.encode()).hexdigest()[:16].upper()
    link = f"https://mbreciept.cbe.com.et/{receipt_id}"

    order = await place_order(client, bot_h, catalog.p5.id)
    response = await claim(
        client, bot_h, order["order_number"], link, method="bank_transfer"
    )

    assert response.status_code == 201, response.text
    assert response.json()["payment"]["status"] == "verified"
    assert response.json()["payment"]["claimed_reference"] == transaction_id
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"

    payment_id = response.json()["payment"]["id"]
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
    assert token not in str(payload)
    assert transaction_id not in str(payload)
    assert link not in str(payload)


async def test_customer_can_paste_cbe_bank_receipt_inside_text_without_device_sms(
    client, bot_h, device_h, catalog
):
    token = "zYxW9876vU543210tSrQ"
    receipt_id = f"v2-{token}"
    transaction_id = "FT" + hashlib.sha256(receipt_id.encode()).hexdigest()[:16].upper()
    link = f"https://mbreciept.cbe.com.et/{receipt_id}"

    order = await place_order(client, bot_h, catalog.p5.id)
    response = await client.post(
        f"{API}/bot/orders/{order['order_number']}/payment",
        json={
            "telegram_id": 1001,
            "method": "bank_transfer",
            "pasted_text": f"Here is my CBE receipt: {link}",
        },
        headers=bot_h,
    )

    assert response.status_code == 201, response.text
    assert response.json()["payment"]["status"] == "verified"
    assert response.json()["payment"]["claimed_reference"] == transaction_id
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"


async def test_conflicting_android_sms_sends_cbe_receipt_payment_to_review(
    client, bot_h, device_h, catalog
):
    token = "conflict1234567890"
    receipt_id = f"v2-{token}"
    link = f"https://mbreciept.cbe.com.et/{receipt_id}"

    order = await place_order(client, bot_h, catalog.p5.id)
    sms_response = await sms(
        client, device_h, S.cbe_bank(amount="6.00", token=token)
    )
    assert sms_response.status_code == 200, sms_response.text

    response = await claim(
        client, bot_h, order["order_number"], link, method="bank_transfer"
    )

    assert response.status_code == 201, response.text
    assert response.json()["payment"]["status"] == "needs_review"
    assert (await get_order(client, bot_h, order["order_number"]))["status"] != "paid"


async def test_customer_receipt_with_different_id_matches_android_sms_by_ft_reference(
    client, bot_h, device_h, catalog, monkeypatch
):
    async def same_transaction_different_receipts(receipt_id):
        token = receipt_id.rsplit("/", 1)[-1]
        return CBEReceipt(
            receipt_id=token,
            transaction_id="FT26341W4XNL",
            status="COMPLETED",
            amount_credited=Decimal("5.00"),
            currency="ETB",
            debit_account="1**7537",
            credit_account="1**9029",
            debit_account_holder="Abebe Kebede Tesfaye",
            credit_account_holder="Test Owner",
            occurred_at=datetime.now(UTC),
        )

    monkeypatch.setattr(
        "app.services.sms_ingest.fetch_cbe_receipt",
        same_transaction_different_receipts,
    )
    monkeypatch.setattr(
        "app.api.routes.bot.fetch_cbe_receipt",
        same_transaction_different_receipts,
    )

    customer_receipt_id = "v2-CustomerReceipt67890"

    sms_response = await sms(
        client,
        device_h,
        S.cbe_bank(amount="5.00", token="SenderReceipt12345"),
    )
    assert sms_response.status_code == 200, sms_response.text

    order = await place_order(client, bot_h, catalog.p5.id)
    response = await claim(
        client,
        bot_h,
        order["order_number"],
        f"https://mbreciept.cbe.com.et/{customer_receipt_id}",
        method="bank_transfer",
    )

    assert response.status_code == 201, response.text
    assert response.json()["payment"]["status"] == "verified"
    assert response.json()["payment"]["claimed_reference"] == "FT26341W4XNL"
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"


async def test_cbe_receipt_currency_mismatch_is_rejected(client, bot_h, catalog, monkeypatch):
    from app.services.cbe_receipts import CBEReceipt

    async def wrong_currency(_receipt_id):
        return CBEReceipt(
            receipt_id="v2-aBcD1234eFgH5678iJkL",
            transaction_id="FT1234567890ABCD",
            status="COMPLETED",
            amount_credited=Decimal("5.00"),
            currency="USD",
            debit_account="1**7537",
            credit_account="1**9029",
            debit_account_holder="Test Sender",
            credit_account_holder="Test Owner",
            occurred_at=datetime(2026, 11, 18, 10, 0, tzinfo=UTC),
        )

    monkeypatch.setattr("app.api.routes.bot.fetch_cbe_receipt", wrong_currency)
    order = await place_order(client, bot_h, catalog.p5.id)
    response = await claim(
        client, bot_h, order["order_number"],
        "https://mbreciept.cbe.com.et/v2-aBcD1234eFgH5678iJkL",
        method="bank_transfer",
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "cbe_receipt_wrong_currency"


async def test_cbe_receipt_amount_mismatch_is_rejected(client, bot_h, catalog, monkeypatch):
    from app.services.cbe_receipts import CBEReceipt

    async def wrong_amount(_receipt_id):
        return CBEReceipt(
            receipt_id="v2-aBcD1234eFgH5678iJkL",
            transaction_id="FT1234567890ABCD",
            status="COMPLETED",
            amount_credited=Decimal("7.00"),
            currency="ETB",
            debit_account="1**7537",
            credit_account="1**9029",
            debit_account_holder="Test Sender",
            credit_account_holder="Test Owner",
            occurred_at=datetime(2026, 11, 18, 10, 0, tzinfo=UTC),
        )

    monkeypatch.setattr("app.api.routes.bot.fetch_cbe_receipt", wrong_amount)
    order = await place_order(client, bot_h, catalog.p5.id)
    response = await claim(
        client, bot_h, order["order_number"],
        "https://mbreciept.cbe.com.et/v2-aBcD1234eFgH5678iJkL",
        method="bank_transfer",
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "cbe_receipt_amount_mismatch"


async def test_incomplete_cbe_receipt_is_rejected(client, bot_h, catalog, monkeypatch):
    from app.services.cbe_receipts import CBEReceipt

    async def incomplete_receipt(_receipt_id):
        return CBEReceipt(
            receipt_id="v2-aBcD1234eFgH5678iJkL",
            transaction_id="FT1234567890ABCD",
            status="PENDING",
            amount_credited=Decimal("5.00"),
            currency="ETB",
            debit_account="1**7537",
            credit_account="1**9029",
            debit_account_holder="Test Sender",
            credit_account_holder="Test Owner",
            occurred_at=datetime(2026, 11, 18, 10, 0, tzinfo=UTC),
        )

    monkeypatch.setattr("app.api.routes.bot.fetch_cbe_receipt", incomplete_receipt)
    order = await place_order(client, bot_h, catalog.p5.id)
    response = await claim(
        client, bot_h, order["order_number"],
        "https://mbreciept.cbe.com.et/v2-aBcD1234eFgH5678iJkL",
        method="bank_transfer",
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "cbe_receipt_not_completed"


async def test_cbe_receipt_service_unavailable_is_retryable(client, bot_h, catalog, monkeypatch):
    from app.services.cbe_receipts import CBEReceiptUnavailable

    async def unavailable(_receipt_id):
        raise CBEReceiptUnavailable("CBE unavailable")

    monkeypatch.setattr("app.api.routes.bot.fetch_cbe_receipt", unavailable)
    order = await place_order(client, bot_h, catalog.p5.id)
    response = await claim(
        client, bot_h, order["order_number"],
        "https://mbreciept.cbe.com.et/v2-aBcD1234eFgH5678iJkL",
        method="bank_transfer",
    )

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "cbe_receipt_unavailable"


async def test_invalid_cbe_receipt_url_is_rejected(client, bot_h, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    response = await claim(
        client, bot_h, order["order_number"],
        "https://mbreciept.cbe.com.et/not-a-valid-receipt",
        method="bank_transfer",
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "invalid_cbe_receipt"


async def test_claim_then_telebirr_sms_verifies(client, bot_h, device_h, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    c = await claim(client, bot_h, order["order_number"], "DKX12ABC3D", method="telebirr")
    assert c.json()["payment"]["status"] == "pending"

    r = await sms(client, device_h, S.telebirr_received(amount="5.00", txn="DKX12ABC3D"), sender="127")
    assert r.json()["status"] == "payment" and r.json()["transaction_status"] == "matched"
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"


async def test_cbe_bank_matches_receiving_account_independently_of_device_link(
    client, device_h, db, super_h, monkeypatch
):
    account = ReceivingAccount(
        method=PaymentMethod.BANK_TRANSFER,
        label="Second CBE account",
        account_name="Second Owner",
        account_number="21234",
        instructions="Test only",
        is_active=True,
    )
    db.add(account)
    await db.commit()
    await db.refresh(account)

    async def receipt_for_second_account(receipt_id):
        return CBEReceipt(
            receipt_id=receipt_id.rsplit("/", 1)[-1],
            transaction_id="FTUNIQUE123456789",
            status="COMPLETED",
            amount_credited=Decimal("5.00"),
            currency="ETB",
            debit_account="1**7537",
            credit_account="2**1234",
            debit_account_holder="Abebe Kebede Tesfaye",
            credit_account_holder="Second Owner",
            occurred_at=datetime(2026, 11, 18, 10, 0, tzinfo=UTC),
        )

    monkeypatch.setattr(
        "app.services.sms_ingest.fetch_cbe_receipt",
        receipt_for_second_account,
    )

    response = await sms(
        client, device_h,
        S.cbe_bank(amount="5.00", token="secondAccount123456789"),
    )
    assert response.status_code == 200, response.text

    transactions = (
        await client.get(f"{API}/admin/bank-transactions", headers=super_h)
    ).json()
    assert len(transactions) == 1
    assert transactions[0]["receiving_account_id"] == str(account.id)
    assert transactions[0]["cbe_recipient_matches"] is True
    assert transactions[0]["cbe_verified"] is True


async def test_cbe_bank_with_no_matching_receiving_account_requires_review(
    client, device_h, db, super_h
):
    account = await db.scalar(
        select(ReceivingAccount).where(
            ReceivingAccount.method == PaymentMethod.BANK_TRANSFER
        )
    )
    account.account_number = "99999"
    await db.commit()

    response = await sms(
        client, device_h,
        S.cbe_bank(amount="5.00", token="noMatchingAccount123456"),
    )
    assert response.status_code == 200, response.text

    transactions = (
        await client.get(f"{API}/admin/bank-transactions", headers=super_h)
    ).json()
    assert len(transactions) == 1
    assert transactions[0]["receiving_account_id"] is None
    assert transactions[0]["cbe_recipient_matches"] is False
    assert transactions[0]["cbe_verified"] is False
    assert "does not match" in transactions[0]["admin_note"]


async def test_cbe_bank_with_ambiguous_receiving_accounts_requires_review(
    client, device_h, db, super_h
):
    second_account = ReceivingAccount(
        method=PaymentMethod.BANK_TRANSFER,
        label="Another matching CBE account",
        account_name="Test Owner",
        account_number="119029",
        instructions="Test only",
        is_active=True,
    )
    db.add(second_account)
    await db.commit()

    response = await sms(
        client, device_h,
        S.cbe_bank(amount="5.00", token="ambiguousAccount123456"),
    )
    assert response.status_code == 200, response.text

    transactions = (
        await client.get(f"{API}/admin/bank-transactions", headers=super_h)
    ).json()
    assert len(transactions) == 1
    assert transactions[0]["receiving_account_id"] is None
    assert transactions[0]["cbe_recipient_matches"] is None
    assert transactions[0]["cbe_verified"] is False
    assert "multiple accounts" in transactions[0]["admin_note"]



async def test_actual_cbe_birr_credit_sms_creates_one_transaction(
    client, device_h, super_h
):
    message = (
        "Dear MINTESNOT, your CBE Birr account has been credited with "
        "5.00Br. from Bezawit Sebsbe Wolde on 18/11/26 23:54,"
        "Txn ID DKI91VSM7O1. Your balance is 3,513.24Br. Thank you!"
    )
    received_at = "2026-11-19T00:10:00+03:00"

    # First delivery must create a payment and transaction.
    first_response = await sms(
        client,
        device_h,
        message,
        sender="CBE Birr",
        received_at=received_at,
    )

    assert first_response.status_code == 200, first_response.text
    first = first_response.json()

    assert first["status"] == "payment"
    assert first["duplicate"] is False
    assert first["message_id"] is not None
    assert first["transaction_id"] is not None

    transaction_id = first["transaction_id"]

    # Re-delivering the exact same SMS must not create another transaction.
    second_response = await sms(
        client,
        device_h,
        message,
        sender="CBE Birr",
        received_at=received_at,
    )

    assert second_response.status_code == 200, second_response.text
    second = second_response.json()

    assert second["status"] == "payment"
    assert second["duplicate"] is True
    assert second["transaction_id"] == transaction_id

    # Verify that exactly one transaction exists.
    transactions_response = await client.get(
        f"{API}/admin/bank-transactions",
        headers=super_h,
    )

    assert transactions_response.status_code == 200
    transactions = transactions_response.json()

    assert len(transactions) == 1

    transaction = transactions[0]

    assert transaction["id"] == transaction_id
    assert transaction["method"] == "cbe_birr"
    assert Decimal(str(transaction["amount"])) == Decimal("5.00")
    assert transaction["reference"] == "DKI91VSM7O1"
    assert transaction["sender_name"] == "Bezawit Sebsbe Wolde"
    assert transaction["sender_phone"] is None
    # API timestamps are serialized in UTC.
    # 23:54 Ethiopia time (UTC+3) equals 20:54 UTC.
    occurred_at = datetime.fromisoformat(
        transaction["occurred_at"]
    )
    assert occurred_at == datetime(2026, 11, 18, 20, 54, tzinfo=UTC)

    # Verify the original SMS was stored and linked to the transaction.
    messages_response = await client.get(
        f"{API}/admin/device-messages",
        headers=super_h,
    )

    assert messages_response.status_code == 200
    messages = messages_response.json()

    stored_message = next(
        item for item in messages
        if item["id"] == first["message_id"]
    )

    assert stored_message["status"] == "payment"
    assert stored_message["body"] == message
    assert stored_message["bank_transaction_id"] == transaction_id


async def test_cbe_mobile_banking_debit_is_stored_for_review_without_transaction(
    client, device_h, super_h
):
    message = (
        "Dear Test Sender A debit transaction of ETB 5.00 has occurred "
        "on your account 1**8219. Service charge of ETB 0.00 and VAT(15%) "
        "of ETB 0.00 and Disaster Recovery(5%) of 0.00 with total of "
        "ETB 5.00. Your current balance is ETB 125,816.54. "
        "Thanks for Banking with CBE. "
        "https://mbreciept.cbe.com.et/v2-aBcD1234eFgH5678iJkL"
    )

    response = await sms(client, device_h, message, sender="CBE")

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "outgoing_review"
    assert result["message_id"] is not None
    assert result["transaction_id"] is None

    messages = (
        await client.get(
            f"{API}/admin/device-messages",
            params={"status": "outgoing_review"},
            headers=super_h,
        )
    ).json()

    assert len(messages) == 1
    assert messages[0]["status"] == "outgoing_review"
    assert messages[0]["body"] == message
    assert messages[0]["bank_transaction_id"] is None
    assert "does not confirm" in messages[0]["detail"]

    transactions = (
        await client.get(
            f"{API}/admin/bank-transactions",
            headers=super_h,
        )
    ).json()
    assert transactions == []

async def test_outgoing_sms_can_be_marked_reviewed_and_retained_in_history(
    client, device_h, super_h, admin_h
):
    message = (
        "Dear Test Sender A debit transaction of ETB 5.00 has occurred "
        "on your account 1**8219. Service charge of ETB 0.00 and VAT(15%) "
        "of ETB 0.00 and Disaster Recovery(5%) of 0.00 with total of "
        "ETB 5.00. Your current balance is ETB 125,816.54. "
        "Thanks for Banking with CBE."
    )
    ingested = await sms(client, device_h, message, sender="CBE")
    assert ingested.status_code == 200
    message_id = ingested.json()["message_id"]
    assert message_id is not None

    review_url = f"{API}/admin/device-messages/{message_id}/review"

    # A regular admin must not be able to resolve global SMS review records.
    denied = await client.post(review_url, headers=admin_h)
    assert denied.status_code == 403

    reviewed = await client.post(review_url, headers=super_h)
    assert reviewed.status_code == 200, reviewed.text
    reviewed_data = reviewed.json()
    assert reviewed_data["id"] == message_id
    assert reviewed_data["reviewed_by"] is not None
    assert reviewed_data["reviewed_at"] is not None

    # It disappears from the pending list.
    pending = await client.get(
        f"{API}/admin/device-messages",
        params={"status": "outgoing_review", "pending_only": "true"},
        headers=super_h,
    )
    assert pending.status_code == 200
    assert all(item["id"] != message_id for item in pending.json())

    # The historical record remains accessible by the default query.
    history = await client.get(
        f"{API}/admin/device-messages",
        params={"status": "outgoing_review"},
        headers=super_h,
    )
    assert history.status_code == 200
    saved = next(item for item in history.json() if item["id"] == message_id)
    assert saved["reviewed_by"] == reviewed_data["reviewed_by"]
    assert saved["reviewed_at"] == reviewed_data["reviewed_at"]
    assert saved["body"] == message

    # Repeated review is rejected rather than silently changing the audit record.
    repeated = await client.post(review_url, headers=super_h)
    assert repeated.status_code == 409

    missing = await client.post(
        f"{API}/admin/device-messages/{uuid.uuid4()}/review",
        headers=super_h,
    )
    assert missing.status_code == 404


# ------------------------------------------------------------- what is NOT a payment
async def test_airtime_recharge_is_ignored_and_not_stored(client, device_h, super_h):
    first = await sms(client, device_h, S.telebirr_recharge(), sender="127")
    second = await sms(client, device_h, S.telebirr_recharge(), sender="127")

    for response in (first, second):
        assert response.status_code == 200
        assert response.json()["status"] == "not_payment"
        assert response.json()["message_id"] is None
        assert response.json()["duplicate"] is False
        assert response.json()["transaction_id"] is None

    assert (await client.get(f"{API}/admin/bank-transactions", headers=super_h)).json() == []
    assert (await client.get(f"{API}/admin/device-messages", headers=super_h)).json() == []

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
    monkeypatch.setattr(settings, "AUTO_VERIFY_MAX_AMOUNT", Decimal(5))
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


async def test_telebirr_to_cbe_bank_sms_extracts_bank_reference(client, bot_h, device_h, db, catalog):
    order = await place_order(client, bot_h, catalog.p5.id)
    message = (
        "You have transferred ETB 5.00 successfully. "
        "Your telebirr transaction number is DL372T7U59 and "
        "your bank transaction number is FT26337NMLD8. "
        "Receipt: https://transactioninfo.ethiotelecom.et/receipt/DL372T7U59"
    )

    response = await client.post(
        f"{API}/bot/orders/{order['order_number']}/payment",
        headers=bot_h,
        json={
            "telegram_id": 1001,
            "method": "bank_transfer",
            "pasted_text": message,
        },
    )

    assert response.status_code == 201, response.text
    assert response.json()["payment"]["status"] == "pending"

    payment = await db.scalar(
        select(Payment).where(Payment.claimed_reference == "FT26337NMLD8")
    )
    assert payment is not None
    assert payment.method == PaymentMethod.BANK_TRANSFER
    assert payment.status.value == "pending"


async def test_telebirr_to_cbe_bank_claim_then_receiving_sms_verifies(
    client, bot_h, device_h, db, catalog, monkeypatch
):
    bank_reference = "FT26337NMLD8"
    token = "telebirrToCbeBank1234"

    async def matching_cbe_receipt(_receipt_id):
        return CBEReceipt(
            receipt_id=f"v2-{token}",
            transaction_id=bank_reference,
            status="COMPLETED",
            amount_credited=Decimal("5.00"),
            currency="ETB",
            debit_account="1**7537",
            credit_account="1**9029",
            debit_account_holder="Abebe Kebede Tesfaye",
            credit_account_holder="Test Owner",
            occurred_at=datetime.now(UTC),
        )

    monkeypatch.setattr(
        "app.services.sms_ingest.fetch_cbe_receipt",
        matching_cbe_receipt,
    )

    order = await place_order(client, bot_h, catalog.p5.id)
    telebirr_message = (
        "You have transferred ETB 5.00 successfully. "
        "Your telebirr transaction number is DL372T7U59 and "
        f"your bank transaction number is {bank_reference}."
    )
    claim_response = await client.post(
        f"{API}/bot/orders/{order['order_number']}/payment",
        headers=bot_h,
        json={
            "telegram_id": 1001,
            "method": "bank_transfer",
            "pasted_text": telebirr_message,
        },
    )

    assert claim_response.status_code == 201, claim_response.text
    assert claim_response.json()["payment"]["claimed_reference"] == bank_reference
    assert claim_response.json()["payment"]["status"] == "pending"

    sms_response = await sms(
        client,
        device_h,
        S.cbe_bank(token=token),
        sender="CBE",
    )

    assert sms_response.status_code == 200, sms_response.text
    assert sms_response.json()["transaction_status"] == "matched"
    payment = await db.scalar(
        select(Payment).where(Payment.claimed_reference == bank_reference)
    )
    assert payment is not None
    assert payment.status.value == "verified"
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"


async def test_bank_transfer_can_also_use_a_reference(client, bot_h, device_h, catalog):
    token = "aBcD1234eFgH5678iJkL"
    await sms(client, device_h, S.cbe_bank(amount="5.00", token=token))
    receipt_id = f"v2-{token}"
    transaction_id = "FT" + hashlib.sha256(receipt_id.encode()).hexdigest()[:16].upper()
    order = await place_order(client, bot_h, catalog.p5.id)
    c = await claim(client, bot_h, order["order_number"], transaction_id, method="bank_transfer")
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

async def test_deleting_unmatched_transaction_preserves_original_sms(
    client, device_h, super_h
):
    body = S.cbe_birr(amount="5.00", txn="DELETE-SMS-TEST-01")

    # Ingest the SMS and confirm it creates an unmatched transaction.
    response = await sms(client, device_h, body, sender="CBEBirr")
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "payment"
    assert result["transaction_status"] == "unmatched"

    transaction_id = result["transaction_id"]
    message_id = result["message_id"]

    # Confirm the original SMS is stored and linked to the transaction.
    messages = (
        await client.get(
            f"{API}/admin/device-messages",
            headers=super_h,
        )
    ).json()
    message = next(item for item in messages if item["id"] == message_id)
    assert message["body"] == body
    assert message["bank_transaction_id"] == transaction_id

    # Permanently delete the unmatched transaction.
    deleted = await client.post(
        f"{API}/admin/bank-transactions/{transaction_id}/ignore",
        json={"reason": "Test permanent deletion"},
        headers=super_h,
    )
    assert deleted.status_code == 200, deleted.text

    # The original SMS must survive, with its transaction link cleared.
    messages = (
        await client.get(
            f"{API}/admin/device-messages",
            headers=super_h,
        )
    ).json()
    message = next(item for item in messages if item["id"] == message_id)
    assert message["body"] == body
    assert message["bank_transaction_id"] is None

    # The transaction itself must no longer exist.
    transactions = (
        await client.get(
            f"{API}/admin/bank-transactions",
            headers=super_h,
        )
    ).json()
    assert all(item["id"] != transaction_id for item in transactions)
