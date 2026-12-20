import asyncio

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.methods import SendMessage

from bot.reward_notify import _notification_message, deliver_outbox

GIFT_ITEM = {
    "outbox_id": "reward-outbox-123",
    "lease_token": "reward-lease-456",
    "attempts": 1,
    "recipient_telegram_id": 123456789,
    "event_type": "personal_gift_assigned",
    "payload": {
        "campaign_name": "Welcome Gift",
        "reward_type": "store_credit",
        "reward_value": "100.00",
        "currency": "ETB",
        "product_name": None,
    },
}

DELIVERY_ITEM = {
    **GIFT_ITEM,
    "outbox_id": "delivery-outbox-123",
    "lease_token": "delivery-lease-456",
    "event_type": "reward_delivery_completed",
    "payload": {
        "campaign_name": "Milestone Reward",
        "reward_type": "physical_gift",
        "product_name": "Premium Package",
    },
}


MILESTONE_ITEM = {
    **GIFT_ITEM,
    "outbox_id": "milestone-outbox-123",
    "lease_token": "milestone-lease-456",
    "event_type": "milestone_reward_issued",
    "payload": {
        "campaign_name": "Five Order Milestone",
        "reward_value": "25.00",
        "currency": "ETB",
        "product_name": "Bonus Package",
        "delivery_pending": False,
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

    async def claim_reward_customer_notification_outbox(self, limit=20):
        return self.claimed[:limit]

    async def acknowledge_reward_customer_notification_sent(
        self, outbox_id, lease_token
    ):
        self.sent_acks.append((outbox_id, lease_token))
        return {"status": "sent"}

    async def fail_reward_customer_notification_outbox(
        self, outbox_id, lease_token, error, permanent=False
    ):
        self.failed_acks.append(
            (outbox_id, lease_token, error, permanent)
        )
        return {"status": "failed" if permanent else "pending"}


class FakeStore:
    def __init__(self, lang="en"):
        self.lang = lang
        self.language_requests = []

    async def get_lang(self, chat_id):
        self.language_requests.append(chat_id)
        return self.lang


@pytest.mark.parametrize("lang", ["en", "am"])
def test_personal_gift_notification_message(lang):
    message = _notification_message(GIFT_ITEM, lang)

    assert "Welcome Gift" in message
    assert "100.00" in message
    assert "ETB" in message
    assert "store_credit" in message


@pytest.mark.parametrize("lang", ["en", "am"])
def test_delivery_completed_notification_message(lang):
    message = _notification_message(DELIVERY_ITEM, lang)

    assert "Milestone Reward" in message
    assert "Premium Package" in message
    assert "My Rewards" in message or "ሽልማቶቼ" in message


@pytest.mark.parametrize(
    ("delivery_pending", "expected"),
    [
        (False, "credited"),
        (True, "awarded"),
    ],
)
def test_referral_reward_issued_notification(delivery_pending, expected):
    item = {
        **GIFT_ITEM,
        "event_type": "referral_reward_issued",
        "payload": {
            "campaign_name": "Referral Campaign",
            "reward_value": "250.00",
            "currency": "ETB",
            "delivery_pending": delivery_pending,
        },
    }

    message = _notification_message(item, "en")

    assert expected in message.lower()
    assert "Referral Campaign" in message
    assert "250.00 ETB" in message
    assert "My Rewards" in message
    if delivery_pending:
        assert "Delivery is pending" in message
    else:
        assert "Delivery is pending" not in message


@pytest.mark.parametrize("lang", ["en", "am"])
@pytest.mark.parametrize("delivery_pending", [False, True])
def test_milestone_reward_issued_notification(lang, delivery_pending):
    item = {
        **MILESTONE_ITEM,
        "payload": {
            **MILESTONE_ITEM["payload"],
            "delivery_pending": delivery_pending,
        },
    }

    message = _notification_message(item, lang)

    assert "Five Order Milestone" in message

    if delivery_pending:
        assert "Bonus Package" in message
        if lang == "en":
            assert "pending" in message
    else:
        assert "25.00" in message
        assert "ETB" in message
        if lang == "en":
            assert "credited" in message

    if lang == "am":
        assert any(0x1200 <= ord(char) <= 0x137F for char in message)


def test_notification_message_escapes_untrusted_values():
    item = {
        **DELIVERY_ITEM,
        "payload": {
            **DELIVERY_ITEM["payload"],
            "campaign_name": "Gift <script> & Co",
            "product_name": "Package <unsafe> & item",
        },
    }

    message = _notification_message(item, "en")

    assert "<script>" not in message
    assert "&lt;script&gt;" in message
    assert "Gift &lt;script&gt; &amp; Co" in message
    assert "Package &lt;unsafe&gt; &amp; item" in message


def test_delivery_notification_does_not_expose_private_details():
    item = {
        **DELIVERY_ITEM,
        "payload": {
            **DELIVERY_ITEM["payload"],
            "delivery_reference": "PRIVATE-REFERENCE",
            "delivery_notes": "PRIVATE NOTES",
            "delivery_details": "PRIVATE DETAILS",
        },
    }

    message = _notification_message(item, "en")

    assert "PRIVATE-REFERENCE" not in message
    assert "PRIVATE NOTES" not in message
    assert "PRIVATE DETAILS" not in message


def test_unsupported_event_type_is_rejected():
    item = {**GIFT_ITEM, "event_type": "unknown_event"}

    with pytest.raises(ValueError, match="Unsupported reward notification"):
        _notification_message(item, "en")


@pytest.mark.parametrize(
    ("item", "recipient_id"),
    [(GIFT_ITEM, 123456789), (DELIVERY_ITEM, 123456789), (MILESTONE_ITEM, 123456789)],
)
def test_successful_delivery_is_acknowledged(item, recipient_id):
    async def scenario():
        bot = FakeBot()
        backend = FakeBackend(claimed=[item])
        store = FakeStore("en")

        await deliver_outbox(bot, backend, store)

        assert len(bot.messages) == 1
        sent = bot.messages[0]
        assert sent["chat_id"] == recipient_id
        assert sent["parse_mode"] == "HTML"
        assert backend.sent_acks == [
            (item["outbox_id"], item["lease_token"])
        ]
        assert backend.failed_acks == []
        assert store.language_requests == [recipient_id]

    asyncio.run(scenario())


def test_delivery_failure_is_reported_for_retry():
    async def scenario():
        bot = FakeBot(failure=RuntimeError("simulated failure"))
        backend = FakeBackend(claimed=[GIFT_ITEM])

        await deliver_outbox(bot, backend, FakeStore())

        assert bot.messages == []
        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1
        assert "RuntimeError" in backend.failed_acks[0][2]
        assert backend.failed_acks[0][3] is False

    asyncio.run(scenario())


def test_blocked_recipient_failure_is_permanent():
    async def scenario():
        error = TelegramForbiddenError(
            method=SendMessage(chat_id=123456789, text="test"),
            message="Forbidden: bot was blocked by the user",
        )
        backend = FakeBackend(claimed=[GIFT_ITEM])

        await deliver_outbox(FakeBot(failure=error), backend, FakeStore())

        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1
        assert "TelegramForbiddenError" in backend.failed_acks[0][2]
        assert backend.failed_acks[0][3] is True

    asyncio.run(scenario())


def test_chat_not_found_failure_is_permanent():
    async def scenario():
        error = TelegramBadRequest(
            method=SendMessage(chat_id=123456789, text="test"),
            message="Bad Request: chat not found",
        )
        backend = FakeBackend(claimed=[GIFT_ITEM])

        await deliver_outbox(FakeBot(failure=error), backend, FakeStore())

        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1
        assert backend.failed_acks[0][3] is True

    asyncio.run(scenario())


def test_unknown_event_is_marked_permanent():
    async def scenario():
        item = {**GIFT_ITEM, "event_type": "unknown_event"}
        backend = FakeBackend(claimed=[item])

        await deliver_outbox(FakeBot(), backend, FakeStore())

        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1
        assert "Unsupported reward notification" in backend.failed_acks[0][2]
        assert backend.failed_acks[0][3] is True

    asyncio.run(scenario())


def test_delivery_defaults_to_english_without_saved_language():
    async def scenario():
        class NoLanguageStore:
            async def get_lang(self, chat_id):
                return None

        bot = FakeBot()
        backend = FakeBackend(claimed=[GIFT_ITEM])

        await deliver_outbox(bot, backend, NoLanguageStore())

        assert len(bot.messages) == 1
        assert "personal gift" in bot.messages[0]["text"].lower()
        assert backend.sent_acks == [
            (GIFT_ITEM["outbox_id"], GIFT_ITEM["lease_token"])
        ]

    asyncio.run(scenario())


def test_acknowledgement_failure_does_not_mark_sent_notification_failed():
    async def scenario():
        class AckFailingBackend(FakeBackend):
            async def acknowledge_reward_customer_notification_sent(
                self, outbox_id, lease_token
            ):
                raise RuntimeError("simulated acknowledgement failure")

        bot = FakeBot()
        backend = AckFailingBackend(claimed=[GIFT_ITEM])

        await deliver_outbox(bot, backend, FakeStore())

        assert len(bot.messages) == 1
        assert backend.sent_acks == []
        assert backend.failed_acks == []

    asyncio.run(scenario())


def test_batch_continues_after_one_notification_delivery_fails():
    async def scenario():
        class FirstSendFailsBot(FakeBot):
            def __init__(self):
                super().__init__()
                self.calls = 0

            async def send_message(self, **kwargs):
                self.calls += 1
                if self.calls == 1:
                    raise RuntimeError("first delivery failed")
                self.messages.append(kwargs)

        second_item = {
            **GIFT_ITEM,
            "outbox_id": "second-outbox",
            "lease_token": "second-lease",
            "recipient_telegram_id": 987654321,
        }
        bot = FirstSendFailsBot()
        backend = FakeBackend(claimed=[GIFT_ITEM, second_item])

        await deliver_outbox(bot, backend, FakeStore())

        assert len(bot.messages) == 1
        assert bot.messages[0]["chat_id"] == 987654321
        assert len(backend.failed_acks) == 1
        assert backend.failed_acks[0][0] == GIFT_ITEM["outbox_id"]
        assert backend.failed_acks[0][3] is False
        assert backend.sent_acks == [
            (second_item["outbox_id"], second_item["lease_token"])
        ]

    asyncio.run(scenario())
