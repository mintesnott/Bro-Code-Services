import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bot import handlers
from bot.keyboards import campaigns_kb
from bot.texts import t


@pytest.mark.parametrize("lang", ["en", "am"])
def test_discount_campaign_screen_displays_campaign_details(monkeypatch, lang):
    async def run():
        campaigns = [
            {
                "id": "campaign-1",
                "name": "Summer Sale",
                "description": "Discount on eligible products",
                "reward_type": "percentage",
                "reward_value": "15",
                "currency": "ETB",
                "max_discount_amount": "500",
                "minimum_paid_orders": 2,
                "minimum_purchase_amount": "1000",
                "remaining_claims": 12,
            },
            {
                "id": "campaign-2",
                "name": "Fixed Discount",
                "reward_type": "fixed_amount",
                "reward_value": "100",
                "currency": "ETB",
            },
        ]
        backend = SimpleNamespace(
            campaigns=AsyncMock(return_value=campaigns)
        )
        target = SimpleNamespace(answer=AsyncMock())
        captured = {}

        async def fake_send(target_arg, message, markup=None):
            captured["message"] = message
            captured["markup"] = markup

        monkeypatch.setattr(handlers, "_send", fake_send)

        await handlers.show_campaigns(target, lang, backend)

        backend.campaigns.assert_awaited_once()
        message = captured["message"]

        assert "Summer Sale" in message
        assert "Discount on eligible products" in message
        assert "15.00%" in message
        assert "500" in message
        assert "2" in message
        assert "1000" in message
        assert "12" in message
        assert "Fixed Discount" in message
        assert "100" in message

        buttons = [
            button
            for row in captured["markup"].inline_keyboard
            for button in row
        ]
        callbacks = [button.callback_data for button in buttons]

        assert "campaignclaim:campaign-1" in callbacks
        assert "campaignclaim:campaign-2" in callbacks
        assert "menu:campaigns" in callbacks
        assert "menu:home" in callbacks

    asyncio.run(run())


@pytest.mark.parametrize("lang", ["en", "am"])
def test_discount_campaign_screen_handles_empty_campaigns(monkeypatch, lang):
    async def run():
        backend = SimpleNamespace(campaigns=AsyncMock(return_value=[]))
        target = SimpleNamespace(answer=AsyncMock())
        captured = {}

        async def fake_send(target_arg, message, markup=None):
            captured["message"] = message
            captured["markup"] = markup

        monkeypatch.setattr(handlers, "_send", fake_send)

        await handlers.show_campaigns(target, lang, backend)

        backend.campaigns.assert_awaited_once()
        assert captured["message"] == t(lang, "campaigns_empty")
        assert captured["markup"] is not None

    asyncio.run(run())


@pytest.mark.parametrize("lang", ["en", "am"])
def test_discount_campaign_keyboard_has_correct_claim_callbacks(lang):
    markup = campaigns_kb(
        lang,
        [{"id": "first"}, {"id": "second"}],
    )

    callbacks = [
        button.callback_data
        for row in markup.inline_keyboard
        for button in row
    ]

    assert callbacks == [
        "campaignclaim:first",
        "campaignclaim:second",
        "menu:campaigns",
        "menu:home",
    ]


def test_discount_campaign_claim_success(monkeypatch):
    async def run():
        call = SimpleNamespace(
            data="campaignclaim:campaign-1",
            from_user=SimpleNamespace(id=12345),
        )
        backend = SimpleNamespace(
            claim_campaign=AsyncMock(return_value={"code": "SAVE15"})
        )
        captured = {}

        async def fake_send(target, message, markup=None):
            captured["message"] = message

        monkeypatch.setattr(handlers, "_lang", AsyncMock(return_value="en"))
        monkeypatch.setattr(handlers, "_ensure_customer", AsyncMock())
        monkeypatch.setattr(handlers, "_send", fake_send)

        await handlers.claim_campaign(call, object(), backend)

        handlers._ensure_customer.assert_awaited_once_with(
            backend, call.from_user
        )
        backend.claim_campaign.assert_awaited_once_with(
            "campaign-1", 12345
        )
        assert "SAVE15" in captured["message"]

    asyncio.run(run())


def test_discount_campaign_claim_failure(monkeypatch):
    async def run():
        from bot.api import BackendError

        call = SimpleNamespace(
            data="campaignclaim:campaign-1",
            from_user=SimpleNamespace(id=12345),
        )
        backend = SimpleNamespace(
            claim_campaign=AsyncMock(
                side_effect=BackendError(status=400, code="campaign_unavailable", message="Campaign unavailable")
            )
        )
        captured = {}

        async def fake_send(target, message, markup=None):
            captured["message"] = message

        monkeypatch.setattr(handlers, "_lang", AsyncMock(return_value="en"))
        monkeypatch.setattr(handlers, "_ensure_customer", AsyncMock())
        monkeypatch.setattr(handlers, "_send", fake_send)

        await handlers.claim_campaign(call, object(), backend)

        assert captured["message"] == t("en", "campaign_claim_failed")

    asyncio.run(run())


@pytest.mark.parametrize("lang", ["en", "am"])
def test_referral_invite_already_rewarded_shows_friendly_message(monkeypatch, lang):
    async def run():
        from bot.api import BackendError

        call = SimpleNamespace(
            data="referralinvite:campaign-1",
            from_user=SimpleNamespace(id=12345),
        )
        backend = SimpleNamespace(
            create_referral_invite=AsyncMock(
                side_effect=BackendError(
                    status=409,
                    code=None,
                    message="You have already received the reward available for this referral campaign.",
                )
            )
        )
        captured = {}

        async def fake_send(target, message, markup=None):
            captured["message"] = message

        monkeypatch.setattr(handlers, "_lang", AsyncMock(return_value=lang))
        monkeypatch.setattr(handlers, "_send", fake_send)

        await handlers.create_referral_link(call, object(), object(), backend)

        assert captured["message"] == t(lang, "referral_reward_already_received")

    asyncio.run(run())
