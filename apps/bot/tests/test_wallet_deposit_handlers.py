import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bot import handlers
from bot.texts import t


@pytest.mark.parametrize(
    ("method", "submitted", "expected_field"),
    [
        (
            "bank_transfer",
            "https://mbreciept.cbe.com.et/v2-ABCDEFGHIJ",
            "proof_url",
        ),
        ("telebirr", "DL123456789", "reference"),
    ],
)
def test_wallet_deposit_reference_sends_correct_payload(
    monkeypatch, method, submitted, expected_field
):
    async def run():
        monkeypatch.setattr(
            handlers, "_lang", AsyncMock(return_value="en")
        )
        state = SimpleNamespace(
            get_data=AsyncMock(
                return_value={
                    "method": method,
                    "amount": "100.00",
                    "receiving_account_id": "account-1",
                }
            ),
            clear=AsyncMock(),
        )
        message = SimpleNamespace(
            text=submitted,
            from_user=SimpleNamespace(id=12345),
            answer=AsyncMock(),
        )
        backend = SimpleNamespace(
            create_wallet_deposit=AsyncMock(
                return_value={
                    "amount": "100.00",
                    "currency": "ETB",
                    "status": "pending",
                }
            )
        )

        await handlers.wallet_deposit_get_reference(
            message, state, object(), backend
        )

        payload = backend.create_wallet_deposit.await_args.args[0]
        assert payload[expected_field] == submitted
        other_field = "reference" if expected_field == "proof_url" else "proof_url"
        assert other_field not in payload
        state.clear.assert_awaited_once()

    asyncio.run(run())


@pytest.mark.parametrize(
    ("method", "submitted", "expected_message"),
    [
        (
            "bank_transfer",
            "FT123456789",
            "wallet_deposit_invalid_cbe_receipt_link",
        ),
        (
            "bank_transfer",
            "Here is my receipt",
            "wallet_deposit_invalid_cbe_receipt_link",
        ),
        (
            "telebirr",
            "https://example.com/receipt",
            "wallet_deposit_invalid_reference",
        ),
        (
            "unknown",
            "DL123456789",
            "wallet_deposit_invalid_reference",
        ),
    ],
)
def test_wallet_deposit_reference_rejects_wrong_input(
    monkeypatch, method, submitted, expected_message
):
    async def run():
        monkeypatch.setattr(
            handlers, "_lang", AsyncMock(return_value="en")
        )
        state = SimpleNamespace(
            get_data=AsyncMock(return_value={"method": method})
        )
        message = SimpleNamespace(
            text=submitted,
            from_user=SimpleNamespace(id=12345),
            answer=AsyncMock(),
        )
        backend = SimpleNamespace(create_wallet_deposit=AsyncMock())

        await handlers.wallet_deposit_get_reference(
            message, state, object(), backend
        )

        backend.create_wallet_deposit.assert_not_awaited()
        message.answer.assert_awaited_once_with(
            t("en", expected_message)
        )

    asyncio.run(run())
