import asyncio

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.methods import SendMessage

from bot.wallet_notify import _notification_message, deliver_outbox


CUSTOMER_ITEM = {
    "outbox_id": "wallet-outbox-123",
    "lease_token": "wallet-lease-456",
    "attempts": 1,
    "recipient_type": "customer",
    "recipient_telegram_id": 123456789,
    "event_type": "customer_verified",
    "deposit": {
        "id": "deposit-123",
        "amount": "125.50",
        "currency": "ETB",
        "method": "telebirr",
        "claimed_reference": "TXN-12345",
        "verification_method": "auto",
    },
    "customer": {
        "full_name": "Test Customer",
        "telegram_username": "test_customer",
        "telegram_id": 123456789,
    },
}

ADMIN_ITEM = {
    **CUSTOMER_ITEM,
    "outbox_id": "wallet-admin-outbox-123",
    "lease_token": "wallet-admin-lease-456",
    "recipient_type": "admin",
    "recipient_telegram_id": 9001,
    "event_type": "admin_manually_approved",
    "deposit": {
        **CUSTOMER_ITEM["deposit"],
        "verification_method": "manual",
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

    async def claim_wallet_deposit_notification_outbox(self, limit=20):
        return self.claimed[:limit]

    async def acknowledge_wallet_deposit_notification_sent(
        self, outbox_id, lease_token
    ):
        self.sent_acks.append((outbox_id, lease_token))
        return {"status": "sent"}

    async def fail_wallet_deposit_notification_outbox(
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
def test_customer_notification_message(lang):
    message = _notification_message(CUSTOMER_ITEM, lang)

    assert "125.50" in message
    assert "ETB" in message
    assert "telebirr" in message
    assert "TXN-12345" in message
    assert "<code>TXN-12345</code>" in message


@pytest.mark.parametrize("lang", ["en", "am"])
def test_rejected_customer_notification_message(lang):
    item = {
        **CUSTOMER_ITEM,
        "event_type": "customer_rejected",
        "deposit": {
            **CUSTOMER_ITEM["deposit"],
            "admin_note": "PRIVATE ADMIN NOTE",
            "review_reason": "INTERNAL REVIEW DETAIL",
        },
    }

    message = _notification_message(item, lang)

    assert "125.50" in message
    assert "ETB" in message
    assert "telebirr" in message
    assert "<code>TXN-12345</code>" in message
    assert "PRIVATE ADMIN NOTE" not in message
    assert "INTERNAL REVIEW DETAIL" not in message


@pytest.mark.parametrize("lang", ["en", "am"])
def test_admin_notification_message(lang):
    message = _notification_message(ADMIN_ITEM, lang)

    assert "Test Customer" in message
    assert "123456789" in message
    assert "125.50" in message
    assert "TXN-12345" in message
    assert "manual" in message


def test_notification_message_escapes_untrusted_values():
    item = {
        **ADMIN_ITEM,
        "customer": {
            **ADMIN_ITEM["customer"],
            "full_name": "Customer <script> & Co",
        },
        "deposit": {
            **ADMIN_ITEM["deposit"],
            "claimed_reference": "REF <unsafe>",
            "method": "bank & transfer",
        },
    }

    message = _notification_message(item, "en")

    assert "<script>" not in message
    assert "&lt;script&gt;" in message
    assert "Customer &lt;script&gt; &amp; Co" in message
    assert "REF &lt;unsafe&gt;" in message
    assert "bank &amp; transfer" in message


def test_unsupported_event_type_is_rejected():
    item = {**CUSTOMER_ITEM, "event_type": "unknown_event"}

    with pytest.raises(ValueError, match="Unsupported wallet notification"):
        _notification_message(item, "en")


@pytest.mark.parametrize(
    ("item", "recipient_id"),
    [
        (CUSTOMER_ITEM, 123456789),
        (ADMIN_ITEM, 9001),
    ],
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
        assert "125.50" in sent["text"]
        assert backend.sent_acks == [
            (item["outbox_id"], item["lease_token"])
        ]
        assert backend.failed_acks == []
        assert store.language_requests == [recipient_id]

    asyncio.run(scenario())


def test_delivery_failure_is_reported_for_retry():
    async def scenario():
        bot = FakeBot(failure=RuntimeError("simulated Telegram failure"))
        backend = FakeBackend(claimed=[CUSTOMER_ITEM])

        await deliver_outbox(bot, backend, FakeStore())

        assert bot.messages == []
        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1

        outbox_id, lease_token, error, permanent = backend.failed_acks[0]

        assert outbox_id == CUSTOMER_ITEM["outbox_id"]
        assert lease_token == CUSTOMER_ITEM["lease_token"]
        assert "RuntimeError" in error
        assert permanent is False

    asyncio.run(scenario())


def test_blocked_recipient_failure_is_permanent():
    async def scenario():
        forbidden = TelegramForbiddenError(
            method=SendMessage(chat_id=123456789, text="test"),
            message="Forbidden: bot was blocked by the user",
        )
        bot = FakeBot(failure=forbidden)
        backend = FakeBackend(claimed=[CUSTOMER_ITEM])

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
        backend = FakeBackend(claimed=[CUSTOMER_ITEM])

        await deliver_outbox(bot, backend, FakeStore())

        assert bot.messages == []
        assert backend.sent_acks == []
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
        bot = FakeBot(failure=error)
        backend = FakeBackend(claimed=[CUSTOMER_ITEM])

        await deliver_outbox(bot, backend, FakeStore())

        assert bot.messages == []
        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1
        assert backend.failed_acks[0][3] is False

    asyncio.run(scenario())


def test_delivery_defaults_to_english_without_saved_language():
    async def scenario():
        class NoLanguageStore:
            async def get_lang(self, chat_id):
                return None

        bot = FakeBot()
        backend = FakeBackend(claimed=[CUSTOMER_ITEM])

        await deliver_outbox(bot, backend, NoLanguageStore())

        assert len(bot.messages) == 1
        assert "Wallet deposit verified" in bot.messages[0]["text"]
        assert backend.sent_acks == [
            (CUSTOMER_ITEM["outbox_id"], CUSTOMER_ITEM["lease_token"])
        ]

    asyncio.run(scenario())
