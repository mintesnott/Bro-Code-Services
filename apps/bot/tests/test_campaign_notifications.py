import asyncio
from copy import deepcopy

from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import SendMessage

from bot.campaign_notify import _campaign_message, deliver_outbox

ITEM = {
    "outbox_id": "campaign-outbox-123",
    "lease_token": "campaign-lease-456",
    "attempts": 1,
    "recipient_telegram_id": 123456789,
    "event_type": "activated",
    "campaign": {
        "name": "Welcome Campaign",
        "description": "A welcome offer.",
        "campaign_type": "discount",
        "reward_type": "percentage",
        "reward_value": "15.00",
        "currency": "ETB",
        "reward_quantity": 1,
        "reward_product_name": None,
        "minimum_purchase_amount": "100.00",
        "max_discount_amount": "50.00",
        "minimum_paid_orders": 2,
        "referrals_required": 0,
        "minimum_qualifying_order_amount": None,
        "minimum_service_amount": None,
        "eligible_products": [{"id": "p1", "name": "Eligible Product"}],
        "eligible_services": [],
        "max_claims": 100,
        "max_winners": None,
        "starts_at": "2026-12-23T00:00:00+00:00",
        "ends_at": "2026-12-31T23:59:00+00:00",
    },
}


class FakeBot:
    def __init__(self, failure=None):
        self.messages = []
        self.failure = failure

    async def send_message(self, **kwargs):
        if self.failure:
            raise self.failure
        self.messages.append(kwargs)


class FakeBackend:
    def __init__(self, claimed=None):
        self.claimed = claimed or []
        self.sent_acks = []
        self.failed_acks = []

    async def claim_campaign_notification_outbox(self, limit=20):
        return self.claimed[:limit]

    async def acknowledge_campaign_notification_sent(self, outbox_id, lease_token):
        self.sent_acks.append((outbox_id, lease_token))

    async def fail_campaign_notification_outbox(
        self, outbox_id, lease_token, error, permanent=False
    ):
        self.failed_acks.append((outbox_id, lease_token, error, permanent))


class FakeStore:
    async def get_lang(self, chat_id):
        raise AssertionError("campaign broadcasts must not read recipient language")


def test_campaign_message_contains_details_and_restrictions():
    message = _campaign_message(ITEM)
    assert "Welcome Campaign" in message
    assert "15.00" in message
    assert "100.00" in message
    assert "Eligible Product" in message
    assert "2026-12-31" in message
    assert not any(0x1200 <= ord(char) <= 0x137F for char in message)



def test_discount_campaign_hides_referral_requirement():
    item = deepcopy(ITEM)
    item["campaign"]["referrals_required"] = 3

    assert _campaign_message(item) == _campaign_message(ITEM)


def test_referral_campaign_shows_referral_requirement():
    item = deepcopy(ITEM)
    item["campaign"]["campaign_type"] = "referral"
    item["campaign"]["referrals_required"] = 3

    without_requirement = deepcopy(item)
    without_requirement["campaign"]["referrals_required"] = 0

    assert _campaign_message(item) != _campaign_message(without_requirement)


def test_campaign_message_uses_custom_heading_and_section_separators():
    message = _campaign_message(ITEM)

    assert message.startswith(
        '<tg-emoji emoji-id="5041852827350074289">'
    )
    assert chr(0x1F195) in message
    assert chr(0x2501) * 18 in message


def test_free_addon_quantity_is_rendered_in_english():
    item = deepcopy(ITEM)
    item["campaign"]["reward_type"] = "free_addon"
    item["campaign"]["reward_product_name"] = "Bonus Product"
    item["campaign"]["reward_quantity"] = 2

    message = _campaign_message(item)

    assert "Bonus Product" in message
    assert "Quantity: 2" in message
    assert not any(0x1200 <= ord(char) <= 0x137F for char in message)


def test_campaign_message_escapes_untrusted_values():
    item = deepcopy(ITEM)
    item["campaign"]["name"] = "Gift <script> & Co"
    message = _campaign_message(item)
    assert "<script>" not in message
    assert "Gift &lt;script&gt; &amp; Co" in message


def test_successful_delivery_is_acknowledged():
    async def scenario():
        bot = FakeBot()
        backend = FakeBackend([ITEM])
        await deliver_outbox(bot, backend, FakeStore())
        assert len(bot.messages) == 1
        assert bot.messages[0]["chat_id"] == 123456789
        assert bot.messages[0]["parse_mode"] == "HTML"
        assert not any(
            0x1200 <= ord(char) <= 0x137F
            for char in bot.messages[0]["text"]
        )
        assert backend.sent_acks == [(ITEM["outbox_id"], ITEM["lease_token"])]
        assert backend.failed_acks == []

    asyncio.run(scenario())


def test_retryable_delivery_failure_is_reported():
    async def scenario():
        backend = FakeBackend([ITEM])
        bot = FakeBot(RuntimeError("simulated failure"))
        await deliver_outbox(bot, backend, FakeStore())
        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1
        assert backend.failed_acks[0][3] is False

    asyncio.run(scenario())


def test_blocked_recipient_failure_is_permanent():
    async def scenario():
        error = TelegramForbiddenError(
            method=SendMessage(chat_id=123456789, text="test"),
            message="Forbidden: bot was blocked by the user",
        )
        backend = FakeBackend([ITEM])
        await deliver_outbox(FakeBot(error), backend, FakeStore())
        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1
        assert backend.failed_acks[0][3] is True

    asyncio.run(scenario())


def test_batch_continues_after_one_delivery_fails():
    async def scenario():
        class FirstFailureBot(FakeBot):
            def __init__(self):
                super().__init__()
                self.calls = 0

            async def send_message(self, **kwargs):
                self.calls += 1
                if self.calls == 1:
                    raise RuntimeError("first delivery failed")
                self.messages.append(kwargs)

        second = deepcopy(ITEM)
        second["outbox_id"] = "second-outbox"
        second["lease_token"] = "second-lease"
        second["recipient_telegram_id"] = 987654321
        backend = FakeBackend([ITEM, second])
        bot = FirstFailureBot()

        await deliver_outbox(bot, backend, FakeStore())

        assert len(bot.messages) == 1
        assert bot.messages[0]["chat_id"] == 987654321
        assert len(backend.failed_acks) == 1
        assert backend.sent_acks == [("second-outbox", "second-lease")]

    asyncio.run(scenario())
