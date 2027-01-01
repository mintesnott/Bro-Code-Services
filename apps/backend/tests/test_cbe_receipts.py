from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx
import pytest

from app.services.cbe_receipts import (
    CBEReceiptInvalid,
    CBEReceiptUnavailable,
    _parse_receipt,
    extract_cbe_receipt_id,
    fetch_cbe_receipt,
    match_cbe_recipient,
)

RECEIPT_ID = "v2-AbCdEf1234567890"

VALID_RESPONSE = {
    "company": {"name": "CBE"},
    "customer": {"name": "Customer"},
    "payment": {
        "payer": "Sender Name",
        "payerAccount": "1********8017",
        "receiver": "Receiver Name",
        "receiverAccount": "1********9029",
        "dateTime": "Nov 16, 2026, 5:29 PM",
        "referenceNo": "FT26320Q4HBD",
        "amount": "700.00 ETB",
        "status": "COMPLETED",
        "totalDebited": "700.00 ETB",
    },
}


def test_extract_cbe_receipt_id_from_token():
    assert extract_cbe_receipt_id(RECEIPT_ID) == RECEIPT_ID


def test_extract_cbe_receipt_id_from_official_receipt_url():
    url = f"https://mbreciept.cbe.com.et/{RECEIPT_ID}"
    assert extract_cbe_receipt_id(url) == RECEIPT_ID


@pytest.mark.parametrize(
    "value",
    [
        "https://example.com/v2-AbCdEf1234567890",
        "http://mbreciept.cbe.com.et/v2-AbCdEf1234567890",
        "https://mbreciept.cbe.com.et.evil.example/v2-AbCdEf1234567890",
        "https://user@mbreciept.cbe.com.et/v2-AbCdEf1234567890",
        "https://mbreciept.cbe.com.et:8443/v2-AbCdEf1234567890",
        "https://mbreciept.cbe.com.et/path/extra",
        "https://mbreciept.cbe.com.et/v2-AbCdEf1234567890?redirect=evil",
        "not-a-receipt",
    ],
)
def test_rejects_invalid_receipt_identifiers_and_urls(value):
    with pytest.raises(CBEReceiptInvalid):
        extract_cbe_receipt_id(value)


def test_parse_valid_receipt():
    receipt = _parse_receipt(VALID_RESPONSE, RECEIPT_ID)

    assert receipt.receipt_id == RECEIPT_ID
    assert receipt.transaction_id == "FT26320Q4HBD"
    assert receipt.status == "COMPLETED"
    assert receipt.amount_credited == Decimal("700.00")
    assert receipt.currency == "ETB"
    assert receipt.debit_account == "1********8017"
    assert receipt.credit_account == "1********9029"
    assert receipt.debit_account_holder == "Sender Name"
    assert receipt.credit_account_holder == "Receiver Name"
    assert receipt.occurred_at == datetime(
        2026, 11, 16, 17, 29, tzinfo=timezone(timedelta(hours=3))
    )


def test_parse_preserves_non_completed_status_for_service_decision():
    data = {
        **VALID_RESPONSE,
        "payment": {**VALID_RESPONSE["payment"], "status": "PENDING"},
    }
    receipt = _parse_receipt(data, RECEIPT_ID)

    assert receipt.status == "PENDING"


@pytest.mark.parametrize(
    "changes",
    [
        {"referenceNo": "invalid"},
        {"amount": "not-a-number ETB"},
        {"amount": "0 ETB"},
        {"amount": "-10.00 ETB"},
        {"amount": "700.00"},
        {"payerAccount": None},
        {"receiverAccount": None},
        {"status": None},
        {"dateTime": "not a date"},
    ],
)
def test_rejects_malformed_receipt_fields(changes):
    data = {
        **VALID_RESPONSE,
        "payment": {**VALID_RESPONSE["payment"], **changes},
    }

    with pytest.raises(CBEReceiptInvalid):
        _parse_receipt(data, RECEIPT_ID)


def test_rejects_missing_payment_object():
    with pytest.raises(CBEReceiptInvalid):
        _parse_receipt({"company": {"name": "CBE"}}, RECEIPT_ID)


def test_rejects_naive_receipt_timestamp():
    data = {
        **VALID_RESPONSE,
        "payment": {
            **VALID_RESPONSE["payment"],
            "dateTime": "2026-11-16T14:29:00",
        },
    }

    with pytest.raises(CBEReceiptInvalid):
        _parse_receipt(data, RECEIPT_ID)


@pytest.mark.asyncio
async def test_fetch_cbe_receipt_uses_fixed_endpoint_and_parses_response(monkeypatch):
    import json

    calls = {}
    body = json.dumps(VALID_RESPONSE).encode()

    class MockStream:
        def __init__(self, body, content_type="application/json", content_length=None):
            self.body = body
            self.headers = {"content-type": content_type}
            if content_length is not None:
                self.headers["content-length"] = str(content_length)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def raise_for_status(self):
            pass

        async def aiter_bytes(self):
            yield self.body

    class MockClient:
        def __init__(self, **kwargs):
            calls["client_kwargs"] = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def stream(self, method, url, headers):
            calls.update(method=method, url=url, headers=headers)
            return MockStream(body, content_length=len(body))

    monkeypatch.setattr("app.services.cbe_receipts.httpx.AsyncClient", MockClient)

    receipt = await fetch_cbe_receipt(RECEIPT_ID)

    assert receipt.transaction_id == "FT26320Q4HBD"
    assert calls["method"] == "GET"
    assert calls["url"].endswith(RECEIPT_ID)
    assert calls["client_kwargs"]["follow_redirects"] is False
    assert calls["client_kwargs"]["timeout"] == 15.0


@pytest.mark.asyncio
@pytest.mark.parametrize("content_type", ["text/html", "text/plain", "application/xml", ""])
async def test_fetch_cbe_receipt_rejects_non_json_content_type(monkeypatch, content_type):
    import json

    body = json.dumps(VALID_RESPONSE).encode()

    class MockStream:
        def __init__(self):
            self.headers = {"content-type": content_type}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def raise_for_status(self):
            pass

        async def aiter_bytes(self):
            yield body

    class MockClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def stream(self, *args, **kwargs):
            return MockStream()

    monkeypatch.setattr("app.services.cbe_receipts.httpx.AsyncClient", MockClient)

    with pytest.raises(CBEReceiptInvalid, match="non-JSON"):
        await fetch_cbe_receipt(RECEIPT_ID)


@pytest.mark.asyncio
async def test_fetch_cbe_receipt_rejects_oversized_declared_content_length(monkeypatch):
    from app.services.cbe_receipts import MAX_CBE_RECEIPT_RESPONSE_BYTES

    class MockStream:
        def __init__(self):
            self.headers = {
                "content-type": "application/json",
                "content-length": str(MAX_CBE_RECEIPT_RESPONSE_BYTES + 1),
            }

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def raise_for_status(self):
            pass

        async def aiter_bytes(self):
            raise AssertionError("Oversized response should be rejected before reading")
            yield b""

    class MockClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def stream(self, *args, **kwargs):
            return MockStream()

    monkeypatch.setattr("app.services.cbe_receipts.httpx.AsyncClient", MockClient)

    with pytest.raises(CBEReceiptInvalid, match="exceeds"):
        await fetch_cbe_receipt(RECEIPT_ID)


@pytest.mark.asyncio
async def test_fetch_cbe_receipt_rejects_oversized_streamed_body(monkeypatch):
    from app.services.cbe_receipts import MAX_CBE_RECEIPT_RESPONSE_BYTES

    class MockStream:
        def __init__(self):
            self.headers = {"content-type": "application/json"}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def raise_for_status(self):
            pass

        async def aiter_bytes(self):
            yield b"x" * (MAX_CBE_RECEIPT_RESPONSE_BYTES + 1)

    class MockClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def stream(self, *args, **kwargs):
            return MockStream()

    monkeypatch.setattr("app.services.cbe_receipts.httpx.AsyncClient", MockClient)

    with pytest.raises(CBEReceiptInvalid, match="exceeds"):
        await fetch_cbe_receipt(RECEIPT_ID)


@pytest.mark.asyncio
async def test_fetch_cbe_receipt_retries_transient_connection_error(monkeypatch):
    import json

    body = json.dumps(VALID_RESPONSE).encode()
    calls = {"attempts": 0}

    class MockStream:
        def __init__(self):
            self.headers = {"content-type": "application/json"}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def raise_for_status(self):
            pass

        async def aiter_bytes(self):
            yield body

    class MockClient:
        def __init__(self, **kwargs):
            assert kwargs["timeout"] == 15.0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def stream(self, *args, **kwargs):
            calls["attempts"] += 1
            if calls["attempts"] == 1:
                raise httpx.ConnectError("temporary connection failure")
            return MockStream()

    async def no_delay(_seconds):
        pass

    monkeypatch.setattr("app.services.cbe_receipts.httpx.AsyncClient", MockClient)
    monkeypatch.setattr("app.services.cbe_receipts.asyncio.sleep", no_delay)

    receipt = await fetch_cbe_receipt(RECEIPT_ID)

    assert calls["attempts"] == 2
    assert receipt.transaction_id == "FT26320Q4HBD"


@pytest.mark.asyncio
async def test_fetch_cbe_receipt_retries_http_503(monkeypatch):
    import json

    body = json.dumps(VALID_RESPONSE).encode()
    calls = {"attempts": 0}

    class MockStream:
        def __init__(self, status_code):
            self.status_code = status_code
            self.headers = {"content-type": "application/json"}
            self.request = httpx.Request("GET", "https://cbe.example/receipt")

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def raise_for_status(self):
            if self.status_code >= 400:
                response = httpx.Response(
                    self.status_code,
                    request=self.request,
                )
                raise httpx.HTTPStatusError(
                    "temporary server error",
                    request=self.request,
                    response=response,
                )

        async def aiter_bytes(self):
            yield body

    class MockClient:
        def __init__(self, **kwargs):
            assert kwargs["timeout"] == 15.0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def stream(self, *args, **kwargs):
            calls["attempts"] += 1
            status_code = 503 if calls["attempts"] == 1 else 200
            return MockStream(status_code)

    async def no_delay(_seconds):
        pass

    monkeypatch.setattr("app.services.cbe_receipts.httpx.AsyncClient", MockClient)
    monkeypatch.setattr("app.services.cbe_receipts.asyncio.sleep", no_delay)

    receipt = await fetch_cbe_receipt(RECEIPT_ID)

    assert calls["attempts"] == 2
    assert receipt.transaction_id == "FT26320Q4HBD"


@pytest.mark.asyncio
async def test_fetch_cbe_receipt_reports_unavailable_service(monkeypatch):
    class MockClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def stream(self, *args, **kwargs):
            raise httpx.ConnectError("connection failed")

    monkeypatch.setattr("app.services.cbe_receipts.httpx.AsyncClient", MockClient)

    with pytest.raises(CBEReceiptUnavailable):
        await fetch_cbe_receipt(RECEIPT_ID)


def test_extract_receipt_id_from_sms_with_extra_text():
    from app.services.cbe_receipts import extract_cbe_receipt_id_from_text

    text = (
        "You received ETB 5.00. "
        "https://mbreciept.cbe.com.et/v2-aBcD1234eFgH5678iJkL "
        "for feedback: https://forms.gle/example"
    )
    assert extract_cbe_receipt_id_from_text(text) == "v2-aBcD1234eFgH5678iJkL"


def test_extract_receipt_id_from_sms_rejects_other_hosts():
    from app.services.cbe_receipts import extract_cbe_receipt_id_from_text

    assert extract_cbe_receipt_id_from_text(
        "https://example.com/v2-aBcD1234eFgH5678iJkL"
    ) is None


def test_match_cbe_account_with_prefix_and_last_four_digits():
    from app.services.cbe_receipts import match_cbe_account

    assert match_cbe_account("1**9029", "1000000009029") is True
    assert match_cbe_account("1**9029", "2000000009029") is False
    assert match_cbe_account("1**9029", "1000000001234") is False


def test_match_cbe_account_with_only_last_four_digits_is_unconfirmed():
    from app.services.cbe_receipts import match_cbe_account

    assert match_cbe_account("********9029", "1000000009029") is None
    assert match_cbe_account("********9029", "1000000001234") is False


def test_match_cbe_account_with_full_number():
    from app.services.cbe_receipts import match_cbe_account

    assert match_cbe_account("1000000009029", "1000000009029") is True
    assert match_cbe_account("1000000009029", "1000000001234") is False



@pytest.mark.parametrize(
    ("masked", "holder", "number", "name", "expected"),
    [
        ("1********9029", "Test Owner", "19029", "Test Owner", True),
        ("********9029", "OWNER TEST", "119029", "Test Owner", True),
        ("1********9029", "Test", "19029", "Test Owner", False),
        ("1********9029", "Test Owner", "19028", "Test Owner", False),
        ("1********9029", None, "19029", "Test Owner", False),
        ("1********9029", "Different Owner", "19029", "Test Owner", False),
        ("1********9028", "Test Owner", "19029", "Test Owner", False),
    ],
)
def test_match_cbe_recipient_requires_account_tail_and_full_name(
    masked, holder, number, name, expected
):
    assert match_cbe_recipient(masked, holder, number, name) is expected
