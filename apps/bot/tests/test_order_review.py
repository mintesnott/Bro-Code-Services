from unittest.mock import MagicMock

from bot import handlers


class FakeState:
    def __init__(self, data):
        self.data = dict(data)

    async def update_data(self, **kwargs):
        self.data.update(kwargs)

    async def get_data(self):
        return dict(self.data)


def render_review(monkeypatch, data, lang="en"):
    import asyncio

    sent = []
    markup = object()

    async def capture_send(target, text, reply_markup=None):
        sent.append((text, reply_markup))

    monkeypatch.setattr(handlers, "_send", capture_send)
    monkeypatch.setattr(
        handlers.kb,
        "purchase_method_kb",
        MagicMock(return_value=markup),
    )

    state = FakeState(data)
    asyncio.run(handlers._show_confirm(object(), state, lang))

    assert state.data["purchase_stage"] == "confirmation"
    assert len(sent) == 1
    assert sent[0][1] is markup
    return sent[0][0]


def test_mobile_card_review_shows_value_discount_and_calculated_total(monkeypatch):
    text = render_review(monkeypatch, {
        "product_name": "Mobile Card",
        "price": "52.80",
        "pricing_mode": "mobile_card",
        "face_value": "66.00",
        "discount_percent": "20",
        "fields": [{"key": "phone_number", "type": "phone_number"}],
        "answers": {"phone_number": "251902586260"},
    })

    assert "REVIEW ORDER" in text
    assert "Item:</b> Mobile Card" in text
    assert "Phone:" in text
    assert "251902586260" in text
    assert "Value: 66.00 ETB" in text
    assert "Discount: -13.20 ETB" in text
    assert "<b>Total: 52.80 ETB</b>" in text
    assert "<i>Tap below to proceed.</i>" in text


def test_regular_product_review_shows_phone_and_value_without_discount(monkeypatch):
    text = render_review(monkeypatch, {
        "product_name": "Premium Subscription",
        "price": "45.00",
        "fields": [
            {"key": "recipient_phone", "type": "recipient_phone"},
            {"key": "account_email", "type": "text", "label": "Email"},
        ],
        "answers": {
            "recipient_phone": "251911223344",
            "account_email": "customer@example.com",
        },
    })

    assert "Item:</b> Premium Subscription" in text
    assert "251911223344" in text
    assert "Value: 45.00 ETB" in text
    assert "Email:" in text
    assert "customer@example.com" in text
    assert "Discount:" not in text
    assert "<b>Total: 45.00 ETB</b>" in text


def test_regular_product_uses_profile_phone_when_no_answer_phone(monkeypatch):
    text = render_review(monkeypatch, {
        "product_name": "Digital Product",
        "price": "25.00",
        "fields": [{"key": "username", "type": "text"}],
        "answers": {"username": "customer123"},
        "profile_phone": "251922334455",
    })

    assert "251922334455" in text
    assert "customer123" in text
    assert "Value: 25.00 ETB" in text


def test_gift_review_uses_recipient_phone_not_buyers_phone(monkeypatch):
    text = render_review(monkeypatch, {
        "product_name": "Gift Subscription",
        "price": "100.00",
        "is_gift": True,
        "gift_recipient_label": "Gift recipient",
        "gift_display_data": {
            "recipient_phone": "251933445566",
            "Recipient name": "Alex",
        },
        "recipient_data": {
            "recipient_phone": "251933445566",
        },
        "answers": {"phone_number": "251900000000"},
        "profile_phone": "251911111111",
    })

    assert "251933445566" in text
    assert "251900000000" not in text
    assert "251911111111" not in text
    assert "Alex" in text
    assert "Value: 100.00 ETB" in text
    assert "Discount:" not in text


def test_amharic_review_uses_amharic_labels_and_prompt(monkeypatch):
    text = render_review(monkeypatch, {
        "product_name": "Mobile Card",
        "price": "52.80",
        "pricing_mode": "mobile_card",
        "face_value": "66.00",
        "discount_percent": "20",
        "fields": [],
        "answers": {},
    }, lang="am")

    assert handlers.t("am", "review_value") in text
    assert handlers.t("am", "review_discount") in text
    assert "Tap below to proceed." not in text


def test_valid_reward_preview_remains_appended_to_review(monkeypatch):
    text = render_review(monkeypatch, {
        "product_name": "Digital Product",
        "price": "90.00",
        "fields": [],
        "answers": {},
        "buy_now_reward_code": "SAVE10",
        "buy_now_reward_preview": {
            "is_valid": True,
            "subtotal_amount": "100.00",
            "eligible_subtotal_amount": "100.00",
            "discount_amount": "10.00",
            "total_amount": "90.00",
            "currency": "ETB",
        },
    })

    expected = handlers.t(
        "en",
        "cart_reward_preview",
        subtotal="100.00",
        eligible="100.00",
        discount="10.00",
        total="90.00",
        currency="ETB",
    )
    assert "<b>Total: 90.00 ETB</b>" in text
    assert expected in text
