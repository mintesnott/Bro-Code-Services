import asyncio
from types import SimpleNamespace

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.methods import SendMessage

from bot import public_activity_notify as activity
from bot.api import BackendError

OUTBOX_ITEM = {
    "outbox_id": "activity-123",
    "lease_token": "lease-456",
    "payload": {
        "event_type": "payment_received",
        "order_number": "ORD***34",
        "product_names": ["Telegram Premium"],
        "amount": "250.00",
        "currency": "ETB",
        "occurred_at": "2026-12-25T10:00:00+03:00",
    },
}


class FakeBot:
    def __init__(self, error=None):
        self.messages = []
        self.error = error

    async def send_message(self, **kwargs):
        if self.error is not None:
            raise self.error
        self.messages.append(kwargs)


class FakeBackend:
    def __init__(self, claimed=None, claim_error=None, ack_error=None):
        self.claimed = claimed or []
        self.claim_error = claim_error
        self.ack_error = ack_error
        self.claim_limits = []
        self.sent_acks = []
        self.failed_acks = []

    async def claim_public_activity_outbox(self, limit=20):
        self.claim_limits.append(limit)
        if self.claim_error is not None:
            raise self.claim_error
        return self.claimed

    async def acknowledge_public_activity_sent(self, outbox_id, lease_token):
        if self.ack_error is not None:
            raise self.ack_error
        self.sent_acks.append((outbox_id, lease_token))

    async def fail_public_activity_outbox(
        self, outbox_id, lease_token, error, permanent=False
    ):
        self.failed_acks.append((outbox_id, lease_token, error, permanent))


def test_public_activity_delivery_sends_and_acknowledges(monkeypatch):
    async def scenario():
        monkeypatch.setattr(activity, "custom_emoji", lambda name: f"[{name}]")
        bot = FakeBot()
        backend = FakeBackend(claimed=[OUTBOX_ITEM])

        await activity.deliver_outbox(
            bot, backend, SimpleNamespace(LOG_CHANNEL_ID="-100123456789")
        )

        assert len(bot.messages) == 1
        message = bot.messages[0]
        assert message["chat_id"] == -100123456789
        assert message["parse_mode"] == "HTML"
        assert "<b>Payment received</b>" in message["text"]
        assert "ORD***34" in message["text"]
        assert "Telegram Premium" in message["text"]
        assert "250.00 ETB" in message["text"]
        assert "2026-12-25 07:00 UTC" in message["text"]
        assert backend.claim_limits == [20]
        assert backend.sent_acks == [("activity-123", "lease-456")]
        assert backend.failed_acks == []

    asyncio.run(scenario())


def test_public_activity_message_escapes_untrusted_fields(monkeypatch):
    monkeypatch.setattr(activity, "custom_emoji", lambda name: "")
    item = {
        "payload": {
            "event_type": "order_created",
            "order_number": "<ORD&123>",
            "product_names": ["<Premium & Plus>"],
            "amount": "<250>",
            "currency": "ET&B",
            "occurred_at": "2026-12-25T10:00:00Z",
        }
    }

    message = activity._activity_message(item)

    assert "&lt;ORD&amp;123&gt;" in message
    assert "&lt;Premium &amp; Plus&gt;" in message
    assert "&lt;250&gt;" in message
    assert "ET&amp;B" in message
    assert "<ORD&123>" not in message
    assert "<Premium & Plus>" not in message


@pytest.mark.parametrize(
    ("payload", "expected_lines"),
    [
        (
            {
                "event_type": "personal_gift_assigned",
                "campaign_name": "Loyal Customer",
                "masked_customer_name": "M***",
                "reward_type": "free_addon",
                "product_name": "Premium & Plus",
                "amount": "18.50",
                "currency": "ETB",
                "occurred_at": "2026-12-25T10:00:00Z",
            },
            [
                "Personal gift assigned",
                "Campaign: Loyal Customer",
                "Reward: Premium &amp; Plus",
                "Customer: M***",
                "Reward cost: 18.50 ETB",
            ],
        ),
        (
            {
                "event_type": "milestone_reward_awarded",
                "campaign_name": "Loyal Customer",
                "reward_type": "store_credit",
                "amount": "100.00",
                "currency": "ETB",
                "occurred_at": "2026-12-25T10:00:00Z",
            },
            ["Milestone reward awarded", "Reward: 100.00 ETB"],
        ),
        (
            {
                "event_type": "referral_reward_awarded",
                "campaign_name": "Refer a Friend",
                "reward_type": "store_credit",
                "amount": "50.00",
                "currency": "ETB",
                "occurred_at": "2026-12-25T10:00:00Z",
            },
            ["Referral reward awarded", "Reward: 50.00 ETB"],
        ),
        (
            {
                "event_type": "discount_redeemed",
                "campaign_name": "Weekend Offer",
                "amount": "25.50",
                "currency": "ETB",
                "occurred_at": "2026-12-25T10:00:00Z",
            },
            ["Discount redeemed", "Discount applied: 25.50 ETB"],
        ),
    ],
)
def test_reward_and_discount_announcements_show_actual_values(
    payload, expected_lines, monkeypatch
):
    monkeypatch.setattr(activity, "custom_emoji", lambda name: "")
    message = activity._activity_message({"payload": payload})

    for expected in expected_lines:
        assert expected in message

    if payload["event_type"] == "personal_gift_assigned":
        assert "M***" in message
        assert "Premium & Plus" not in message


def test_public_activity_message_rejects_malformed_payload():
    with pytest.raises(TypeError):
        activity._activity_message({"payload": "not-a-dictionary"})


@pytest.mark.parametrize(
    "event_type",
    [
        "order_confirmed",
        "order_cancelled",
        "payment_verification_failed",
        "delivery_assigned",
    ],
)
def test_public_activity_message_rejects_excluded_events(event_type):
    with pytest.raises(ValueError, match="Unsupported"):
        activity._activity_message({
            "payload": {
                "event_type": event_type,
                "occurred_at": "2026-12-25T10:00:00Z",
            }
        })


def test_public_activity_message_rejects_unknown_event():
    with pytest.raises(ValueError, match="Unsupported"):
        activity._activity_message({
            "payload": {
                "event_type": "unknown_event",
                "occurred_at": "2026-12-25T10:00:00Z",
            }
        })


def test_malformed_claimed_item_is_permanently_failed():
    async def scenario():
        item = {
            "outbox_id": "activity-bad",
            "lease_token": "lease-bad",
            "payload": None,
        }
        backend = FakeBackend(claimed=[item])

        await activity.deliver_outbox(
            FakeBot(), backend, SimpleNamespace(LOG_CHANNEL_ID="@activity")
        )

        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1
        outbox_id, lease_token, error, permanent = backend.failed_acks[0]
        assert (outbox_id, lease_token) == ("activity-bad", "lease-bad")
        assert "TypeError" in error
        assert permanent is True

    asyncio.run(scenario())


def test_forbidden_telegram_delivery_is_permanent():
    async def scenario():
        error = TelegramForbiddenError(
            method=SendMessage(chat_id=123456789, text="test"),
            message="Forbidden: bot is not a member of the channel",
        )
        backend = FakeBackend(claimed=[OUTBOX_ITEM])

        await activity.deliver_outbox(
            FakeBot(error=error),
            backend,
            SimpleNamespace(LOG_CHANNEL_ID="@activity"),
        )

        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1
        assert "TelegramForbiddenError" in backend.failed_acks[0][2]
        assert backend.failed_acks[0][3] is True

    asyncio.run(scenario())


def test_chat_not_found_is_permanent():
    async def scenario():
        error = TelegramBadRequest(
            method=SendMessage(chat_id=123456789, text="test"),
            message="Bad Request: chat not found",
        )
        backend = FakeBackend(claimed=[OUTBOX_ITEM])

        await activity.deliver_outbox(
            FakeBot(error=error),
            backend,
            SimpleNamespace(LOG_CHANNEL_ID="@activity"),
        )

        assert len(backend.failed_acks) == 1
        assert "TelegramBadRequest" in backend.failed_acks[0][2]
        assert backend.failed_acks[0][3] is True

    asyncio.run(scenario())


def test_other_telegram_bad_request_remains_retryable():
    async def scenario():
        error = TelegramBadRequest(
            method=SendMessage(chat_id=123456789, text="test"),
            message="Bad Request: message is too long",
        )
        backend = FakeBackend(claimed=[OUTBOX_ITEM])

        await activity.deliver_outbox(
            FakeBot(error=error),
            backend,
            SimpleNamespace(LOG_CHANNEL_ID="@activity"),
        )

        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1
        assert backend.failed_acks[0][3] is False

    asyncio.run(scenario())


def test_generic_telegram_failure_is_retryable():
    async def scenario():
        backend = FakeBackend(claimed=[OUTBOX_ITEM])

        await activity.deliver_outbox(
            FakeBot(error=RuntimeError("private internal detail")),
            backend,
            SimpleNamespace(LOG_CHANNEL_ID="@activity"),
        )

        assert len(backend.failed_acks) == 1
        error = backend.failed_acks[0][2]
        assert "RuntimeError" in error
        assert "private internal detail" not in error
        assert backend.failed_acks[0][3] is False

    asyncio.run(scenario())


def test_acknowledgement_failure_does_not_mark_sent_item_failed():
    async def scenario():
        backend = FakeBackend(
            claimed=[OUTBOX_ITEM],
            ack_error=BackendError(503, "simulated_failure", "backend unavailable"),
        )
        bot = FakeBot()

        await activity.deliver_outbox(
            bot, backend, SimpleNamespace(LOG_CHANNEL_ID="@activity")
        )

        assert len(bot.messages) == 1
        assert backend.sent_acks == []
        assert backend.failed_acks == []

    asyncio.run(scenario())


def test_missing_channel_configuration_does_not_claim_outbox():
    async def scenario():
        backend = FakeBackend(claimed=[OUTBOX_ITEM])
        bot = FakeBot()

        await activity.deliver_outbox(
            bot, backend, SimpleNamespace(LOG_CHANNEL_ID="")
        )

        assert bot.messages == []
        assert backend.claim_limits == []
        assert backend.sent_acks == []
        assert backend.failed_acks == []

    asyncio.run(scenario())


def test_claim_failure_does_not_break_notifier():
    async def scenario():
        backend = FakeBackend(
            claim_error=BackendError(503, "simulated_failure", "backend unavailable")
        )
        bot = FakeBot()

        await activity.deliver_outbox(
            bot, backend, SimpleNamespace(LOG_CHANNEL_ID="@activity")
        )

        assert bot.messages == []
        assert backend.sent_acks == []
        assert backend.failed_acks == []

    asyncio.run(scenario())

@pytest.mark.parametrize(
    ("event_type", "expected_title"),
    [
        ("service_completed", "Service completed"),
        ("deposit_submitted", "Deposit submitted"),
        ("deposit_approved", "Deposit approved"),
        ("deposit_rejected", "Deposit rejected"),
        ("order_created", "Order created"),
        ("payment_received", "Payment received"),
        ("delivery_completed", "Delivery completed"),
        ("customer_registered", "New customer registered"),
        ("personal_gift_assigned", "Personal gift assigned"),
        ("milestone_reward_awarded", "Milestone reward awarded"),
        ("referral_reward_awarded", "Referral reward awarded"),
        ("discount_redeemed", "Discount redeemed"),
    ],
)
def test_all_public_activity_event_types_format(event_type, expected_title, monkeypatch):
    monkeypatch.setattr(activity, "custom_emoji", lambda name: "")
    message = activity._activity_message({
        "payload": {
            "event_type": event_type,
            "occurred_at": "2026-12-25T10:00:00Z",
        }
    })

    assert f"<b>{expected_title}</b>" in message
    assert "2026-12-25 10:00 UTC" in message