import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bot import handlers
from bot.keyboards import referral_campaigns_kb
from bot.texts import t


@pytest.mark.parametrize("lang", ["en", "am"])
def test_referral_screen_displays_campaign_and_customer_progress(monkeypatch, lang):
    async def run():
        campaigns = [
            {
                "campaign_id": "ref-1",
                "name": "Invite and Earn",
                "description": "Invite friends to qualify",
                "reward_value": "250",
                "currency": "ETB",
                "reward_type": "store_credit",
                "referrals_required": 3,
                "eligible_product_names": ["Referral Test Product"],
                "minimum_qualifying_order_amount": "50",
                "max_winners": 4,
                "ends_at": "2026-12-31T23:59:00+03:00",
            },
            {
                "campaign_id": "ref-2",
                "name": "Second Campaign",
                "reward_value": "100",
                "currency": "ETB",
                "reward_type": "fixed_amount",
                "referrals_required": 2,
            },
        ]
        progress = [
            {
                "campaign_id": "ref-1",
                "pending_referrals": 2,
                "qualified_referrals": 1,
                "claim_status": "FULFILLED",
            }
        ]
        backend = SimpleNamespace(
            referral_campaigns=AsyncMock(return_value=campaigns),
            referral_progress=AsyncMock(return_value=progress),
        )
        target = SimpleNamespace(answer=AsyncMock())
        captured = {}

        async def fake_send(target_arg, message, markup=None):
            captured["message"] = message
            captured["markup"] = markup

        monkeypatch.setattr(handlers, "_send", fake_send)

        await handlers.show_referrals(target, lang, backend, 12345)

        backend.referral_campaigns.assert_awaited_once()
        backend.referral_progress.assert_awaited_once_with(12345)

        message = captured["message"]
        assert "Invite and Earn" in message
        assert "Invite friends to qualify" in message
        assert "250.00" in message
        assert "ETB" in message
        assert "store_credit" in message
        assert "2" in message
        assert "1" in message
        assert "3" in message
        assert "FULFILLED" in message
        assert "Referral Test Product" in message
        assert "50.00" in message
        assert "4" in message
        assert "31/12/2026" in message

        # The second campaign has no separate progress record.
        # Its campaign data should be used as the fallback.
        assert "Second Campaign" in message
        assert "100.00" in message

        buttons = [
            button
            for row in captured["markup"].inline_keyboard
            for button in row
        ]
        callbacks = [button.callback_data for button in buttons]
        assert "refinvite:ref-1" in callbacks
        assert "refinvite:ref-2" in callbacks
        assert "menu:campaigns" in callbacks

    asyncio.run(run())


@pytest.mark.parametrize("lang", ["en", "am"])
def test_referral_screen_handles_empty_campaigns(monkeypatch, lang):
    async def run():
        backend = SimpleNamespace(
            referral_campaigns=AsyncMock(return_value=[]),
            referral_progress=AsyncMock(return_value=[]),
        )
        target = SimpleNamespace(answer=AsyncMock())
        captured = {}

        async def fake_send(target_arg, message, markup=None):
            captured["message"] = message
            captured["markup"] = markup

        monkeypatch.setattr(handlers, "_send", fake_send)

        await handlers.show_referrals(target, lang, backend, 12345)

        backend.referral_campaigns.assert_awaited_once()
        backend.referral_progress.assert_awaited_once_with(12345)
        assert captured["message"] == t(lang, "referrals_empty")
        assert captured["markup"] is not None
        assert len(captured["markup"].inline_keyboard) == 1

    asyncio.run(run())


@pytest.mark.parametrize("lang", ["en", "am"])
def test_referral_campaign_keyboard_uses_campaign_ids(lang):
    markup = referral_campaigns_kb(
        lang,
        [
            {"campaign_id": "ref-1", "name": "First"},
            {"campaign_id": "ref-2", "name": "Second"},
        ],
    )

    callbacks = [
        button.callback_data
        for row in markup.inline_keyboard
        for button in row
    ]

    assert callbacks == [
        "refinvite:ref-1",
        "refinvite:ref-2",
        "menu:campaigns",
    ]


@pytest.mark.parametrize("lang", ["en", "am"])
def test_milestone_screen_displays_progress_and_reward(monkeypatch, lang):
    async def run():
        backend = SimpleNamespace(
            milestone_progress=AsyncMock(return_value=[
                {
                    "name": "Complete 5 orders",
                    "description": "Reach the target to earn store credit",
                    "completed_orders": 2,
                    "minimum_completed_orders": 5,
                    "reward_value": "100",
                    "currency": "ETB",
                    "reward_type": "store_credit",
                    "claim_status": "LOCKED",
                }
            ])
        )
        target = SimpleNamespace(answer=AsyncMock())
        captured = {}

        async def fake_send(target_arg, message, markup=None):
            captured["message"] = message

        monkeypatch.setattr(handlers, "_send", fake_send)
        await handlers.show_milestones(target, lang, backend, 12345)

        message = captured["message"]
        assert "\\n" not in message
        assert "\n" in message
        assert "Complete 5 orders" in message
        assert "Reach the target to earn store credit" in message
        assert "2 / 5" in message
        assert "100" in message
        assert "ETB" in message
        assert "store_credit" in message
        assert "LOCKED" in message

    asyncio.run(run())



@pytest.mark.parametrize("lang", ["en", "am"])
def test_referral_invite_displays_terms_without_internal_ids(monkeypatch, lang):
    async def run():
        invite = {
            "start_parameter": "ref_test_token",
            "name": "Invite and Earn",
            "description": "Invite friends to qualify",
            "eligible_product_names": ["Referral Test Product"],
            "minimum_qualifying_order_amount": "75",
            "reward_type": "store_credit",
            "reward_value": "250",
            "currency": "ETB",
            "referrals_required": 3,
            "max_winners": 5,
            "expires_at": "2026-12-31T23:59:00+03:00",
            "campaign_id": "internal-campaign-id",
            "eligible_product_ids": ["internal-product-id"],
        }
        backend = SimpleNamespace(
            create_referral_invite=AsyncMock(return_value=invite)
        )
        call = SimpleNamespace(
            from_user=SimpleNamespace(id=12345),
            data="refinvite:internal-campaign-id",
        )
        bot = SimpleNamespace(
            get_me=AsyncMock(
                return_value=SimpleNamespace(username="urbrocodebot")
            )
        )
        captured = {}

        async def fake_send(target, message, markup=None):
            captured["message"] = message
            captured["markup"] = markup

        monkeypatch.setattr(handlers, "_lang", AsyncMock(return_value=lang))
        monkeypatch.setattr(handlers, "_send", fake_send)

        await handlers.create_referral_link(
            call, bot, object(), backend
        )

        backend.create_referral_invite.assert_awaited_once_with(
            12345, "internal-campaign-id"
        )
        bot.get_me.assert_awaited_once()

        message = captured["message"]
        assert "Invite and Earn" in message
        assert "Referral Test Product" in message
        assert "75.00" in message
        assert "250.00" in message
        assert "ETB" in message
        assert "3" in message
        assert "5" in message
        assert "31/12/2026" in message
        assert "internal-campaign-id" not in message
        assert "internal-product-id" not in message
        assert "https://t.me/urbrocodebot?start=ref_test_token" in message
        assert captured["markup"] is not None

    asyncio.run(run())
