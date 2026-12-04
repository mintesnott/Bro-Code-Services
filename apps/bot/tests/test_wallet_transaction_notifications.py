import asyncio

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.methods import SendMessage

from bot.wallet_transaction_notify import _notification_message, deliver_outbox

DEBIT_ITEM = {
    "outbox_id": "wallet-tx-outbox-123",
    "lease_token": "wallet-tx-lease-456",
    "attempts": 1,
    "recipient_telegram_id": 123456789,
    "event_type": "wallet_debited",
    "transaction": {
        "id": "transaction-123",
        "type": "debit",
        "amount": "125.50",
        "currency": "ETB",
        "balance_after": "374.50",
    },
    "customer": {
        "full_name": "Test Customer",
        "telegram_id": 123456789,
    },
}

REFUND_ITEM = {
    **DEBIT_ITEM,
    "outbox_id": "wallet-refund-outbox-123",
    "lease_token": "wallet-refund-lease-456",
    "event_type": "wallet_refunded",
    "transaction": {
        **DEBIT_ITEM["transaction"],
        "type": "refund",
        "amount": "50.00",
        "balance_after": "424.50",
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

    async def claim_wallet_transaction_notification_outbox(self, limit=20):
        return self.claimed[:limit]

    async def acknowledge_wallet_transaction_notification_sent(
        self, outbox_id, lease_token
    ):
        self.sent_acks.append((outbox_id, lease_token))
        return {"status": "sent"}

    async def fail_wallet_transaction_notification_outbox(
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
@pytest.mark.parametrize(
    ("item", "expected_amount", "expected_balance"),
    [
        (DEBIT_ITEM, "125.50", "374.50"),
        (REFUND_ITEM, "50.00", "424.50"),
    ],
)
def test_transaction_notification_message(
    lang, item, expected_amount, expected_balance
):
    message = _notification_message(item, lang)

    assert expected_amount in message
    assert expected_balance in message
    assert "ETB" in message


def test_notification_message_escapes_untrusted_values():
    item = {
        **DEBIT_ITEM,
        "transaction": {
            **DEBIT_ITEM["transaction"],
            "currency": "ETB <unsafe>",
        },
    }

    message = _notification_message(item, "en")

    assert "ETB <unsafe>" not in message
    assert "ETB &lt;unsafe&gt;" in message


def test_unsupported_event_type_is_rejected():
    item = {**DEBIT_ITEM, "event_type": "unknown_event"}

    with pytest.raises(ValueError, match="Unsupported wallet transaction"):
        _notification_message(item, "en")


@pytest.mark.parametrize("item", [DEBIT_ITEM, REFUND_ITEM])
def test_successful_delivery_is_acknowledged(item):
    async def scenario():
        bot = FakeBot()
        backend = FakeBackend(claimed=[item])
        store = FakeStore("en")

        await deliver_outbox(bot, backend, store)

        assert len(bot.messages) == 1
        sent = bot.messages[0]
        assert sent["chat_id"] == item["recipient_telegram_id"]
        assert sent["parse_mode"] == "HTML"
        assert backend.sent_acks == [
            (item["outbox_id"], item["lease_token"])
        ]
        assert backend.failed_acks == []
        assert store.language_requests == [item["recipient_telegram_id"]]

    asyncio.run(scenario())


def test_delivery_failure_is_reported_for_retry():
    async def scenario():
        bot = FakeBot(failure=RuntimeError("simulated Telegram failure"))
        backend = FakeBackend(claimed=[DEBIT_ITEM])

        await deliver_outbox(bot, backend, FakeStore())

        assert bot.messages == []
        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1
        assert "RuntimeError" in backend.failed_acks[0][2]
        assert backend.failed_acks[0][3] is False

    asyncio.run(scenario())


def test_blocked_recipient_failure_is_permanent():
    async def scenario():
        forbidden = TelegramForbiddenError(
            method=SendMessage(chat_id=123456789, text="test"),
            message="Forbidden: bot was blocked by the user",
        )
        bot = FakeBot(failure=forbidden)
        backend = FakeBackend(claimed=[DEBIT_ITEM])

        await deliver_outbox(bot, backend, FakeStore())

        assert bot.messages == []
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
        bot = FakeBot(failure=error)
        backend = FakeBackend(claimed=[DEBIT_ITEM])

        await deliver_outbox(bot, backend, FakeStore())

        assert bot.messages == []
        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1
        assert "TelegramBadRequest" in backend.failed_acks[0][2]
        assert backend.failed_acks[0][3] is True

    asyncio.run(scenario())


def test_delivery_defaults_to_english_without_saved_language():
    async def scenario():
        class NoLanguageStore:
            async def get_lang(self, chat_id):
                return None

        bot = FakeBot()
        backend = FakeBackend(claimed=[DEBIT_ITEM])

        await deliver_outbox(bot, backend, NoLanguageStore())

        assert len(bot.messages) == 1
        assert "Wallet payment completed" in bot.messages[0]["text"]
        assert backend.sent_acks == [
            (DEBIT_ITEM["outbox_id"], DEBIT_ITEM["lease_token"])
        ]

    asyncio.run(scenario())
