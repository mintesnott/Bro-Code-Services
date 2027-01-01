import asyncio

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.methods import SendMessage

from bot.product_description import (
    PRODUCT_DESCRIPTION_EMOJIS,
    render_product_description,
)
from bot.product_notify import _notification_message, deliver_outbox
from bot.visual import EMOJI

PRODUCT_ITEM = {
    "outbox_id": "outbox-product-123",
    "lease_token": "lease-product-456",
    "customer_telegram_id": 123456789,
    "event_type": "new_product",
    "attempts": 1,
    "product": {
        "product_id": "product-uuid-123",
        "name": "Telegram Premium",
        "description": "Instant activation",
        "price": "250.00",
        "currency": "ETB",
        "available_quantity": 8,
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

    async def claim_product_notification_outbox(self, limit=20):
        return self.claimed[:limit]

    async def acknowledge_product_notification_sent(
        self, outbox_id, lease_token
    ):
        self.sent_acks.append((outbox_id, lease_token))
        return {"status": "sent"}

    async def fail_product_notification_outbox(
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


@pytest.mark.parametrize(
    ("event_type", "lang", "badge_key"),
    [
        ("new_product", "en", "new"),
        ("new_product", "am", "new"),
        ("back_in_stock", "en", "notification"),
        ("back_in_stock", "am", "notification"),
    ],
)
def test_notification_message_and_buy_button(event_type, lang, badge_key):
    item = {
        **PRODUCT_ITEM,
        "event_type": event_type,
        "product": {
            **PRODUCT_ITEM["product"],
            "name": "Telegram Premium",
        },
    }

    message, keyboard = _notification_message(item, lang)

    assert "Telegram Premium" in message
    assert "Instant activation" in message
    assert "250.00" in message
    assert EMOJI[badge_key][0] in message

    assert len(keyboard.inline_keyboard) == 3

    [buy_button] = keyboard.inline_keyboard[0]
    [gift_button] = keyboard.inline_keyboard[1]
    [menu_button] = keyboard.inline_keyboard[2]

    assert buy_button.callback_data == "buy:product-uuid-123"
    assert buy_button.icon_custom_emoji_id == EMOJI["cart"][0]

    assert gift_button.callback_data == "purchase:gift:product-uuid-123"
    assert gift_button.icon_custom_emoji_id == EMOJI["gift_product"][0]

    assert menu_button.callback_data == "menu:home"
    assert menu_button.icon_custom_emoji_id == EMOJI["navigation"][0]


def test_notification_message_escapes_untrusted_product_content():
    item = {
        **PRODUCT_ITEM,
        "product": {
            **PRODUCT_ITEM["product"],
            "name": "Premium <script>",
            "description": "Safe & <useful> description",
        },
    }

    message, _ = _notification_message(item, "en")

    assert "<script>" not in message
    assert "&lt;script&gt;" in message
    assert "Safe &amp; &lt;useful&gt; description" in message


def test_unsupported_event_type_is_rejected():
    item = {
        **PRODUCT_ITEM,
        "event_type": "unknown_event",
    }

    with pytest.raises(ValueError, match="Unsupported product notification"):
        _notification_message(item, "en")


def test_successful_delivery_is_acknowledged():
    async def scenario():
        bot = FakeBot()
        backend = FakeBackend(claimed=[PRODUCT_ITEM])
        store = FakeStore("en")

        await deliver_outbox(bot, backend, store)

        assert len(bot.messages) == 1
        sent = bot.messages[0]

        assert sent["chat_id"] == PRODUCT_ITEM["customer_telegram_id"]
        assert sent["parse_mode"] == "HTML"
        assert "Telegram Premium" in sent["text"]
        assert sent["reply_markup"].inline_keyboard[0][0].callback_data == (
            "buy:product-uuid-123"
        )

        assert backend.sent_acks == [
            ("outbox-product-123", "lease-product-456")
        ]
        assert backend.failed_acks == []
        assert store.language_requests == [
            PRODUCT_ITEM["customer_telegram_id"]
        ]

    asyncio.run(scenario())


def test_delivery_failure_is_reported_for_retry():
    async def scenario():
        bot = FakeBot(failure=RuntimeError("simulated Telegram failure"))
        backend = FakeBackend(claimed=[PRODUCT_ITEM])
        store = FakeStore()

        await deliver_outbox(bot, backend, store)

        assert bot.messages == []
        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1

        outbox_id, lease_token, error, permanent = backend.failed_acks[0]

        assert outbox_id == "outbox-product-123"
        assert lease_token == "lease-product-456"
        assert "RuntimeError" in error
        assert permanent is False

    asyncio.run(scenario())


def test_blocked_customer_failure_is_permanent():
    async def scenario():
        forbidden = TelegramForbiddenError(
            method=SendMessage(chat_id=123456789, text="test"),
            message="Forbidden: bot was blocked by the user",
        )
        bot = FakeBot(failure=forbidden)
        backend = FakeBackend(claimed=[PRODUCT_ITEM])

        await deliver_outbox(bot, backend, FakeStore())

        assert bot.messages == []
        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1

        outbox_id, lease_token, error, permanent = backend.failed_acks[0]

        assert outbox_id == "outbox-product-123"
        assert lease_token == "lease-product-456"
        assert "TelegramForbiddenError" in error
        assert permanent is True

    asyncio.run(scenario())


def test_delivery_uses_english_when_customer_has_no_saved_language():
    async def scenario():
        class NoLanguageStore:
            async def get_lang(self, chat_id):
                return None

        bot = FakeBot()
        backend = FakeBackend(claimed=[PRODUCT_ITEM])

        await deliver_outbox(bot, backend, NoLanguageStore())

        assert len(bot.messages) == 1
        assert "Buy now" in bot.messages[0]["reply_markup"].inline_keyboard[0][0].text
        assert backend.sent_acks == [
            ("outbox-product-123", "lease-product-456")
        ]

    asyncio.run(scenario())


def test_chat_not_found_failure_is_permanent():
    async def scenario():
        error = TelegramBadRequest(
            method=SendMessage(chat_id=123456789, text="test"),
            message="Bad Request: chat not found",
        )
        bot = FakeBot(failure=error)
        backend = FakeBackend(claimed=[PRODUCT_ITEM])

        await deliver_outbox(bot, backend, FakeStore())

        assert bot.messages == []
        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1

        outbox_id, lease_token, message, permanent = backend.failed_acks[0]
        assert outbox_id == "outbox-product-123"
        assert lease_token == "lease-product-456"
        assert "TelegramBadRequest" in message
        assert permanent is True

    asyncio.run(scenario())


def test_other_telegram_bad_request_remains_retryable():
    async def scenario():
        error = TelegramBadRequest(
            method=SendMessage(chat_id=123456789, text="test"),
            message="Bad Request: message is too long",
        )
        bot = FakeBot(failure=error)
        backend = FakeBackend(claimed=[PRODUCT_ITEM])

        await deliver_outbox(bot, backend, FakeStore())

        assert bot.messages == []
        assert backend.sent_acks == []
        assert len(backend.failed_acks) == 1
        assert backend.failed_acks[0][3] is False

    asyncio.run(scenario())



def test_product_description_registry_contains_all_20_supplied_ids():
    assert PRODUCT_DESCRIPTION_EMOJIS == {
        "5039827436737397847": "\u2728",
        "5188481279963715781": "\U0001F680",
        "5431736674147114227": "\U0001F5C2",
        "5373001317042101552": "\U0001F4C8",
        "5382013970905309819": "\U0001F399",
        "5240241223632954241": "\U0001F6AB",
        "5431456208487716895": "\U0001F3A8",
        "5373012449597335010": "\U0001F464",
        "5456140674028019486": "\u26A1\uFE0F",
        "5413879192267805083": "\U0001F5D3",
        "5397782960512444700": "\U0001F4CC",
        "5039789890133296083": "\U0001F4B0",
        "5420323339723881652": "\u26A0\uFE0F",
        "5251203410396458957": "\U0001F6E1",
        "5296369303661067030": "\U0001F512",
        "5413704112220949842": "\u23F0",
        "5389060590603874608": "\U0001F645\u200D\u2642\uFE0F",
        "5204045283666703353": "\U0001F4E6",
        "5271628569754222702": "\U0001F4C4",
        "5474535447726143004": "\U0001F4B5",
    }


def test_product_description_preserves_approved_emoji_and_escapes_html():
    description = (
        'Fast & reliable <tg-emoji emoji-id="5039827436737397847">\u2728</tg-emoji> '
        '<b>bold</b> <script>alert("x")</script> '
        '<tg-emoji emoji-id="9999999999999999999">\U0001F4A5</tg-emoji>'
    )

    rendered = render_product_description(description)

    assert '<tg-emoji emoji-id="5039827436737397847">\u2728</tg-emoji>' in rendered
    assert "Fast &amp; reliable" in rendered
    assert "&lt;b&gt;bold&lt;/b&gt;" in rendered
    assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in rendered
    assert "9999999999999999999" not in rendered
    assert "\U0001F4A5" in rendered


def test_product_description_converts_plain_emojis_to_custom_emojis():
    rendered = render_product_description(
        "\u2728 Premium experience\n"
        "\U0001F680 Fast activation\n"
        "\U0001F4E6 Available stock\n"
        "\U0001F4B0 1,999 ETB"
    )

    assert '<tg-emoji emoji-id="5039827436737397847">\u2728</tg-emoji>' in rendered
    assert '<tg-emoji emoji-id="5188481279963715781">\U0001F680</tg-emoji>' in rendered
    assert '<tg-emoji emoji-id="5204045283666703353">\U0001F4E6</tg-emoji>' in rendered
    assert '<tg-emoji emoji-id="5039789890133296083">\U0001F4B0</tg-emoji>' in rendered
    assert "Premium experience" in rendered
    assert "Fast activation" in rendered
    assert "1,999 ETB" in rendered


def test_notification_message_renders_custom_emoji_in_product_description():
    item = {
        **PRODUCT_ITEM,
        "product": {
            **PRODUCT_ITEM["product"],
            "description": (
                '<tg-emoji emoji-id="5188481279963715781">🚀</tg-emoji> '
                'Quick activation'
            ),
        },
    }

    message, _ = _notification_message(item, "en")

    assert '<tg-emoji emoji-id="5188481279963715781">🚀</tg-emoji>' in message
    assert "&lt;tg-emoji" not in message


def test_product_description_does_not_double_wrap_existing_approved_emoji():
    rendered = render_product_description(
        '<tg-emoji emoji-id="5188481279963715781">🚀</tg-emoji> Fast activation'
    )

    assert rendered.count('<tg-emoji emoji-id="5188481279963715781">') == 1
    assert '<tg-emoji emoji-id="5188481279963715781">🚀</tg-emoji>' in rendered

def test_usdt_notification_preserves_fractional_balance_and_disables_gift():
    item = {
        **PRODUCT_ITEM,
        "product": {
            **PRODUCT_ITEM["product"],
            "pricing_mode": "usdt",
            "price": None,
            "usdt_rate": "150.000000",
            "currency": "ETB",
            "available_quantity": "1.234567",
        },
    }

    message, keyboard = _notification_message(item, "en")

    assert "1 USDT = 150.00 ETB" in message
    assert "1.234567 USDT available" in message

    assert len(keyboard.inline_keyboard) == 2
    [buy_button] = keyboard.inline_keyboard[0]
    [menu_button] = keyboard.inline_keyboard[1]

    assert buy_button.callback_data == "buy:product-uuid-123"
    assert menu_button.callback_data == "menu:home"
    assert all(
        button.callback_data != "purchase:gift:product-uuid-123"
        for row in keyboard.inline_keyboard
        for button in row
    )
