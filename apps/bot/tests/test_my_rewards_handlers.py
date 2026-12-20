import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bot import handlers
from bot.texts import t


@pytest.mark.parametrize("lang", ["en", "am"])
def test_my_rewards_screen_handles_empty_rewards(monkeypatch, lang):
    async def run():
        backend = SimpleNamespace(my_rewards=AsyncMock(return_value=[]))
        target = SimpleNamespace(answer=AsyncMock())
        captured = {}

        async def fake_send(target_arg, message, markup=None):
            captured["message"] = message
            captured["markup"] = markup

        monkeypatch.setattr(handlers, "_send", fake_send)

        await handlers.show_rewards(target, lang, backend, 12345)

        backend.my_rewards.assert_awaited_once_with(12345)
        assert t(lang, "my_rewards_title") in captured["message"]
        assert t(lang, "my_rewards_empty") in captured["message"]
        assert captured["markup"] is not None

    asyncio.run(run())


@pytest.mark.parametrize("lang", ["en", "am"])
def test_my_rewards_screen_displays_personal_gift_and_pending_delivery(monkeypatch, lang):
    async def run():
        backend = SimpleNamespace(
            my_rewards=AsyncMock(
                return_value=[
                    {
                        "campaign_name": "Customer Appreciation Gift",
                        "campaign_type": "personal_gift",
                        "reward_type": "physical_gift",
                        "reward_value": "1",
                        "currency": "",
                        "claim_status": "approved",
                        "delivery_status": "pending",
                        "delivery_product_name": "Gift Package",
                        "delivery_quantity": 1,
                        "delivery_reference": "PRIVATE-REFERENCE",
                        "delivery_notes": "PRIVATE-NOTES",
                        "delivery_details": {
                            "Account": "PRIVATE-ACCOUNT",
                        },
                    }
                ]
            )
        )
        target = SimpleNamespace(answer=AsyncMock())
        captured = {}

        async def fake_send(target_arg, message, markup=None):
            captured["message"] = message
            captured["markup"] = markup

        monkeypatch.setattr(handlers, "_send", fake_send)

        await handlers.show_rewards(target, lang, backend, 12345)

        backend.my_rewards.assert_awaited_once_with(12345)

        message = captured["message"]
        assert "Customer Appreciation Gift" in message
        assert "Personal Gift" in message
        assert "Physical Gift" in message
        assert "Approved" in message
        assert "Pending" in message
        assert "Gift Package" in message
        assert "awaiting manual delivery" in message if lang == "en" else "በእጅ" in message
        assert "PRIVATE-REFERENCE" not in message
        assert "PRIVATE-NOTES" not in message
        assert "PRIVATE-ACCOUNT" not in message
        assert captured["markup"] is not None

    asyncio.run(run())


@pytest.mark.parametrize("lang", ["en", "am"])
def test_my_rewards_screen_shows_delivery_details_after_delivery(monkeypatch, lang):
    async def run():
        backend = SimpleNamespace(
            my_rewards=AsyncMock(
                return_value=[
                    {
                        "campaign_name": "Completed Gift",
                        "campaign_type": "personal_gift",
                        "reward_type": "physical_gift",
                        "reward_value": "1",
                        "currency": "",
                        "claim_status": "fulfilled",
                        "delivery_status": "delivered",
                        "delivery_product_name": "Gift Package",
                        "delivery_quantity": 2,
                        "delivery_reference": "DELIVERY-123",
                        "delivery_notes": "Your gift has been delivered.",
                        "delivery_details": {
                            "Product": "Gift Package",
                            "Quantity": "2",
                        },
                    }
                ]
            )
        )
        target = SimpleNamespace(answer=AsyncMock())
        captured = {}

        async def fake_send(target_arg, message, markup=None):
            captured["message"] = message
            captured["markup"] = markup

        monkeypatch.setattr(handlers, "_send", fake_send)

        await handlers.show_rewards(target, lang, backend, 12345)

        message = captured["message"]
        assert "Completed Gift" in message
        assert "Delivered" in message
        assert "DELIVERY-123" in message
        assert "Your gift has been delivered." in message
        assert "Product: Gift Package" in message
        assert "Quantity: 2" in message
        assert captured["markup"] is not None

    asyncio.run(run())

@pytest.mark.parametrize("lang", ["en", "am"])
def test_my_rewards_screen_displays_store_credit_personal_gift(monkeypatch, lang):
    async def run():
        backend = SimpleNamespace(
            my_rewards=AsyncMock(
                return_value=[
                    {
                        "campaign_name": "Customer Appreciation",
                        "campaign_type": "personal_gift",
                        "reward_type": "store_credit",
                        "reward_value": "25.00",
                        "currency": "ETB",
                        "claim_status": "fulfilled",
                        "delivery_status": None,
                    }
                ]
            )
        )
        target = SimpleNamespace(answer=AsyncMock())
        captured = {}

        async def fake_send(target_arg, message, markup=None):
            captured["message"] = message
            captured["markup"] = markup

        monkeypatch.setattr(handlers, "_send", fake_send)

        await handlers.show_rewards(target, lang, backend, 12345)

        backend.my_rewards.assert_awaited_once_with(12345)

        message = captured["message"]
        assert "Customer Appreciation" in message
        assert "Personal Gift" in message
        assert "Store Credit" in message
        assert "25.00" in message
        assert "ETB" in message
        assert "Fulfilled" in message
        assert captured["markup"] is not None

    asyncio.run(run())
