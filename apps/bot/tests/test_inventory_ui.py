import asyncio

import pytest

from bot.keyboards import category_kb, product_kb
from bot.texts import t


@pytest.mark.parametrize("lang", ["en", "am"])
def test_category_keyboard_shows_available_stock(lang):
    markup = category_kb(
        lang,
        {
            "children": [],
            "products": [
                {
                    "id": 17,
                    "name": "Test Product",
                    "price": "25.00",
                    "available_quantity": 4,
                }
            ],
            "parent_id": None,
        },
    )

    buttons = [button for row in markup.inline_keyboard for button in row]
    product_button = next(button for button in buttons if button.callback_data == "prod:17")

    assert t(lang, "stock_available", quantity=4) in product_button.text


@pytest.mark.parametrize("lang", ["en", "am"])
def test_category_keyboard_marks_out_of_stock_product(lang):
    markup = category_kb(
        lang,
        {
            "children": [],
            "products": [
                {
                    "id": 18,
                    "name": "Unavailable Product",
                    "price": "25.00",
                    "available_quantity": 0,
                }
            ],
            "parent_id": None,
        },
    )

    buttons = [button for row in markup.inline_keyboard for button in row]
    product_button = next(button for button in buttons if button.callback_data == "prod:18")

    assert t(lang, "stock_unavailable") in product_button.text


@pytest.mark.parametrize("lang", ["en", "am"])
def test_product_keyboard_only_offers_order_when_stock_is_available(lang):
    available = product_kb(
        lang,
        {"id": 21, "category_id": 5, "available_quantity": 2},
    )
    unavailable = product_kb(
        lang,
        {"id": 22, "category_id": 5, "available_quantity": 0},
    )

    available_callbacks = [
        button.callback_data
        for row in available.inline_keyboard
        for button in row
    ]
    unavailable_callbacks = [
        button.callback_data
        for row in unavailable.inline_keyboard
        for button in row
    ]

    assert "purchase:me:21" in available_callbacks
    assert "purchase:gift:21" in available_callbacks
    assert "purchase:me:22" not in unavailable_callbacks
    assert "purchase:gift:22" not in unavailable_callbacks
    assert "cat:5" in unavailable_callbacks


class FakeState:
    def __init__(self, data=None):
        self.data = data or {}
        self.clear_calls = 0
        self.update_calls = []
        self.state = None

    async def clear(self):
        self.clear_calls += 1

    async def update_data(self, **kwargs):
        self.update_calls.append(kwargs)
        self.data.update(kwargs)

    async def get_data(self):
        return self.data

    async def get_state(self):
        return self.state

    async def set_state(self, state):
        self.state = state


class FakeCall:
    def __init__(self, data):
        from types import SimpleNamespace

        self.data = data
        self.from_user = SimpleNamespace(id=12345)


def test_purchase_stops_when_product_has_no_available_stock(monkeypatch):
    from bot import handlers

    sent = []

    async def fake_lang(store, user_id):
        return "en"

    async def fake_send(target, text, markup=None):
        sent.append((text, markup))

    class FakeBackend:
        async def product(self, product_id):
            return {
                "id": int(product_id),
                "name": "Test Product",
                "price": "25.00",
                "available_quantity": 0,
                "input_fields": [],
            }

    monkeypatch.setattr(handlers, "_lang", fake_lang)
    monkeypatch.setattr(handlers, "_send", fake_send)

    state = FakeState()
    call = FakeCall("purchase:me:17")

    asyncio.run(handlers.purchase_start(call, state, object(), FakeBackend()))

    assert state.clear_calls == 0
    assert state.update_calls == []
    assert len(sent) == 1
    assert sent[0][0] == t("en", "stock_unavailable")


def test_confirm_clears_flow_when_backend_reports_stock_conflict(monkeypatch):
    from bot import handlers
    from bot.api import BackendError

    sent = []

    async def fake_lang(store, user_id):
        return "en"

    async def fake_send(target, text, markup=None):
        sent.append((text, markup))

    async def fake_ensure_customer(backend, user):
        return None

    class FakeBackend:
        async def create_order(self, telegram_id, product_id, answers, **kwargs):
            raise BackendError(409, "insufficient_stock", "Insufficient stock")

    monkeypatch.setattr(handlers, "_lang", fake_lang)
    monkeypatch.setattr(handlers, "_send", fake_send)
    monkeypatch.setattr(handlers, "_ensure_customer", fake_ensure_customer)

    state = FakeState(
        {
            "product_id": 17,
            "product_name": "Test Product",
            "answers": {},
        }
    )
    call = FakeCall("purchase:now")

    asyncio.run(handlers.confirm(
        call,
        state,
        object(),
        FakeBackend(),
        None,
        None,
    ))

    assert state.clear_calls == 1
    assert len(sent) == 1
    assert sent[0][0] == t("en", "stock_changed")
    assert sent[0][1] is not None



@pytest.mark.parametrize("lang", ["en", "am"])
def test_available_products_table_groups_categories_and_formats_currency(lang):
    from bot.handlers import _available_products_messages
    from bot.texts import t

    messages = _available_products_messages(
        [
            (
                "Telecom",
                [
                    {
                        "id": 1,
                        "name": "Data <1GB>",
                        "price": "25",
                        "currency": "ETB",
                        "available_quantity": 4,
                    }
                ],
            ),
            (
                "Gift Cards",
                [
                    {
                        "id": 2,
                        "name": "USDT",
                        "price": "2.50",
                        "currency": "USD",
                        "available_quantity": 3,
                    }
                ],
            ),
        ],
        lang,
    )

    assert len(messages) == 1
    assert t(lang, "available_products_title", count=2) in messages[0]
    assert "<b>Telecom</b>" in messages[0]
    assert "<b>Gift Cards</b>" in messages[0]
    assert "25.00 ETB │ 4" in messages[0]
    assert "2.50 USD │ 3" in messages[0]
    assert "Data &lt;1GB&gt;" in messages[0]
    assert "\\\\n" not in messages[0]
    assert "\\n" not in messages[0]
    assert "\n" in messages[0]


def test_available_products_fetches_nested_categories_and_excludes_zero_stock():
    from bot.handlers import _available_product_groups

    class FakeBackend:
        async def categories(self):
            return [{"id": 10, "name": "Telecom"}]

        async def category(self, category_id):
            if category_id == "10":
                return {
                    "name": "Telecom",
                    "children": [{"id": 11, "name": "Mobile Data"}],
                    "products": [
                        {
                            "id": 1,
                            "name": "Out of stock",
                            "price": "10",
                            "available_quantity": 0,
                        }
                    ],
                }

            return {
                "name": "Mobile Data",
                "children": [],
                "products": [
                    {
                        "id": 2,
                        "name": "Available bundle",
                        "price": "20",
                        "available_quantity": 5,
                    }
                ],
            }

    groups = asyncio.run(_available_product_groups(FakeBackend()))

    assert len(groups) == 1
    assert groups[0][0] == "Telecom › Mobile Data"
    assert [product["id"] for product in groups[0][1]] == [2]


def test_available_products_image_renders_live_catalogue_as_png():
    from io import BytesIO

    from PIL import Image

    from bot.catalog_image import render_catalog_image

    groups = [
        (
            "Telecom",
            [
                {
                    "id": 1,
                    "name": "Daily Data Package",
                    "price": "25.00",
                    "currency": "ETB",
                    "available_quantity": 4,
                },
                {
                    "id": 2,
                    "name": "Weekly Data Package",
                    "price": "100.00",
                    "currency": "ETB",
                    "available_quantity": 2,
                },
            ],
        ),
        (
            "Gift Cards",
            [
                {
                    "id": 3,
                    "name": "Spotify Premium",
                    "price": "5.00",
                    "currency": "USD",
                    "available_quantity": 8,
                },
            ],
        ),
    ]

    image_bytes = render_catalog_image(groups, "en")
    image = Image.open(BytesIO(image_bytes))

    assert image.format == "PNG"
    assert image.width == 1080
    assert image.height > 500


def test_purchase_back_reopens_previous_product_field_and_preserves_other_answers(monkeypatch):
    from bot import handlers

    asked = []

    async def fake_lang(store, user_id):
        return "en"

    async def fake_ask(target, lang, field):
        asked.append(field["key"])

    monkeypatch.setattr(handlers, "_lang", fake_lang)
    monkeypatch.setattr(handlers, "_ask_field", fake_ask)

    fields = [
        {"key": "account_id", "label": "Account ID"},
        {"key": "phone_number", "label": "Phone"},
        {"key": "region", "label": "Region"},
    ]
    state = FakeState({
        "product_id": 17,
        "fields": fields,
        "answers": {
            "account_id": "account-123",
            "phone_number": "+251911111111",
        },
        "index": 2,
        "is_gift": False,
        "purchase_stage": "product_fields",
    })
    state.state = handlers.Flow.field.state

    asyncio.run(handlers.purchase_back(
        FakeCall("purchase:back"),
        state,
        object(),
        object(),
    ))

    assert state.data["index"] == 1
    assert state.data["answers"] == {"account_id": "account-123"}
    assert state.state == handlers.Flow.field
    assert asked == ["phone_number"]


def test_selecting_new_saved_recipient_replaces_old_autofilled_values(monkeypatch):
    from bot import handlers

    async def fake_lang(store, user_id):
        return "en"

    async def fake_start_fields(target, state, lang):
        return None

    class FakeBackend:
        async def saved_recipients(self, telegram_id):
            return [{
                "id": 2,
                "label": "New recipient",
                "recipient_data": {
                    "phone_number": "+251922222222",
                    "telegram_username": "new_user",
                },
            }]

    monkeypatch.setattr(handlers, "_lang", fake_lang)
    monkeypatch.setattr(handlers, "_start_product_fields", fake_start_fields)

    state = FakeState({
        "fields": [
            {"key": "phone_number"},
            {"key": "telegram_username"},
            {"key": "account_id"},
        ],
        "answers": {
            "phone_number": "+251911111111",
            "telegram_username": "old_user",
            "account_id": "account-123",
        },
        "autofilled_keys": ["phone_number", "telegram_username"],
    })

    asyncio.run(handlers.gift_select_recipient(
        FakeCall("gift:recipient:2"),
        state,
        object(),
        FakeBackend(),
    ))

    assert state.data["answers"] == {
        "phone_number": "+251922222222",
        "telegram_username": "new_user",
        "account_id": "account-123",
    }
    assert state.data["autofilled_keys"] == [
        "phone_number",
        "telegram_username",
    ]
    assert state.data["saved_recipient_id"] == "2"


def test_recipient_autofill_only_fills_available_matching_fields():
    from bot.handlers import _autofill_product_answers, _autofilled_product_keys

    fields = [
        {"key": "phone_number"},
        {"key": "telegram_username"},
        {"key": "safaricom_phone_number"},
        {"key": "account_id"},
    ]
    recipient_data = {
        "phone_number": "+251911111111",
        "telegram_username": "",
    }

    answers = _autofill_product_answers(fields, {}, recipient_data)

    assert answers == {"phone_number": "+251911111111"}
    assert _autofilled_product_keys(fields, recipient_data) == ["phone_number"]


def test_gift_enter_recipient_starts_manual_phone_entry(monkeypatch):
    from bot import handlers

    state = FakeState({"saved_recipient_id": "saved-recipient-id"})
    sent = []

    async def fake_lang(store, user_id):
        return "en"

    async def fake_send(target, text, markup=None):
        sent.append((target, text, markup))

    monkeypatch.setattr(handlers, "_lang", fake_lang)
    monkeypatch.setattr(handlers, "_send", fake_send)

    call = FakeCall("gift:enter")
    asyncio.run(handlers.gift_enter_recipient(call, state, object()))

    assert state.state == handlers.Flow.gift_phone
    assert state.data["saved_recipient_id"] is None
    assert state.data["purchase_stage"] == "manual_recipient"
    assert len(sent) == 1
    assert sent[0][0] is call
    assert sent[0][1] == t("en", "recipient_phone_prompt")
    assert sent[0][2] is not None


@pytest.mark.parametrize(
    ("value", "kind"),
    [
        ("+251912345678", "phone_number"),
        ("251912345678", "phone_number"),
        ("0912345678", "phone_number"),
        ("+251712345678", "safaricom_phone_number"),
        ("251712345678", "safaricom_phone_number"),
        ("0712345678", "safaricom_phone_number"),
    ],
)
def test_ethiopian_phone_validator_accepts_supported_formats(value, kind):
    from bot.handlers import _valid_ethiopian_phone

    assert _valid_ethiopian_phone(value, kind)


@pytest.mark.parametrize(
    ("value", "kind"),
    [
        ("+25191234567", "phone_number"),
        ("+2519123456789", "phone_number"),
        ("251812345678", "phone_number"),
        ("091234567", "phone_number"),
        ("09 12345678", "phone_number"),
        ("+251812345678", "phone_number"),
        ("+25171234567", "safaricom_phone_number"),
        ("+2517123456789", "safaricom_phone_number"),
        ("251912345678", "safaricom_phone_number"),
        ("071234567", "safaricom_phone_number"),
        ("07-12345678", "safaricom_phone_number"),
        ("+251912345678", "safaricom_phone_number"),
        ("0912345678", "unknown"),
    ],
)
def test_ethiopian_phone_validator_rejects_invalid_formats(value, kind):
    from bot.handlers import _valid_ethiopian_phone

    assert not _valid_ethiopian_phone(value, kind)
