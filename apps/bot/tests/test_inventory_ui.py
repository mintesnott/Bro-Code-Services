import asyncio
from datetime import UTC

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
def test_category_keyboard_formats_whole_stock_without_decimal_zeros(lang):
    markup = category_kb(
        lang,
        {
            "children": [],
            "products": [{
                "id": 19,
                "name": "Decimal Stock Product",
                "price": "25.00",
                "available_quantity": "45.00000",
            }],
            "parent_id": None,
        },
    )
    buttons = [button for row in markup.inline_keyboard for button in row]
    product_button = next(button for button in buttons if button.callback_data == "prod:19")

    assert t(lang, "stock_available", quantity="45") in product_button.text
    assert "45.00000" not in product_button.text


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



def test_available_products_sends_only_catalogue_image(monkeypatch):
    from datetime import datetime
    from types import SimpleNamespace

    from aiogram.types import Chat, Message

    from bot import handlers

    events = []

    class FakeMessage(Message):
        async def delete(self, **kwargs):
            events.append(("delete", kwargs))

        async def answer_photo(self, photo, **kwargs):
            events.append(("photo", photo, kwargs))

        async def answer(self, text, **kwargs):
            events.append(("text", text, kwargs))

    message = FakeMessage(
        message_id=1,
        date=datetime.now(UTC),
        chat=Chat(id=12345, type="private"),
    )

    class FakeCallback:
        def __init__(self):
            self.message = message
            self.from_user = SimpleNamespace(id=12345)

        async def answer(self):
            events.append(("callback_answer",))

    class FakeBackend:
        pass

    async def fake_lang(store, user_id):
        return "en"

    async def fake_groups(backend):
        return [("Telecom", [{"name": "Data Bundle", "price": "25"}])]

    def fake_render(groups, lang):
        return [b"png-image-1", b"png-image-2"]

    monkeypatch.setattr(handlers, "_lang", fake_lang)
    monkeypatch.setattr(handlers, "_available_product_groups", fake_groups)
    monkeypatch.setattr(handlers, "render_catalog_images", fake_render)

    asyncio.run(
        handlers.show_available_products(
            FakeCallback(), object(), FakeBackend()
        )
    )

    assert [event[0] for event in events] == [
        "photo",
        "delete",
        "photo",
        "callback_answer",
    ]
    first_photo, last_photo = events[0], events[2]
    assert first_photo[2]["reply_markup"] == handlers.kb.available_products_kb("en")
    assert last_photo[2].get("reply_markup") is None
    assert not any(event[0] == "text" for event in events)



def test_available_products_keeps_original_menu_when_first_photo_fails(monkeypatch):
    from datetime import datetime
    from types import SimpleNamespace

    from aiogram.types import Chat, Message

    from bot import handlers

    events = []

    class FakeMessage(Message):
        async def delete(self, **kwargs):
            events.append(("delete", kwargs))

        async def answer_photo(self, photo, **kwargs):
            events.append(("photo_failed", photo, kwargs))
            raise RuntimeError("Simulated photo send failure")

    message = FakeMessage(
        message_id=1,
        date=datetime.now(UTC),
        chat=Chat(id=12345, type="private"),
    )

    class FakeCallback:
        def __init__(self):
            self.message = message
            self.from_user = SimpleNamespace(id=12345)

        async def answer(self):
            events.append(("callback_answer",))

    class FakeBackend:
        pass

    async def fake_lang(store, user_id):
        return "en"

    async def fake_groups(backend):
        return [("Telecom", [{"name": "Data Bundle", "price": "25"}])]

    monkeypatch.setattr(handlers, "_lang", fake_lang)
    monkeypatch.setattr(handlers, "_available_product_groups", fake_groups)
    monkeypatch.setattr(
        handlers, "render_catalog_images", lambda groups, lang: [b"png-image"]
    )

    asyncio.run(
        handlers.show_available_products(
            FakeCallback(), object(), FakeBackend()
        )
    )

    assert [event[0] for event in events] == [
        "photo_failed",
        "callback_answer",
    ]
    assert not any(event[0] == "delete" for event in events)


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

    from bot.catalog_image import render_catalog_images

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

    image_pages = render_catalog_images(groups, "en")

    assert len(image_pages) == 1
    image = Image.open(BytesIO(image_pages[0]))

    assert image.format == "PNG"
    assert image.width == 1080
    assert image.height > 500



def test_catalogue_image_height_is_bounded_for_very_long_product_names():
    from io import BytesIO

    from PIL import Image

    from bot.catalog_image import render_catalog_images

    products = [
        {
            "id": index,
            "name": ("Very long product name " * 500),
            "price": "25.00",
            "currency": "ETB",
            "available_quantity": 4,
        }
        for index in range(15)
    ]

    image_pages = render_catalog_images([("Telecom", products)], "en")

    assert len(image_pages) == 1
    image = Image.open(BytesIO(image_pages[0]))
    assert image.width == 1080
    assert image.height <= 6000


def test_catalogue_image_pages_receive_total_product_count(monkeypatch):
    from bot import catalog_image

    calls = []

    def fake_render(page, lang, total_count=None):
        calls.append((sum(len(items) for _, items in page), total_count))
        return b"png"

    monkeypatch.setattr(catalog_image, "render_catalog_image", fake_render)

    products = [
        {"id": index, "name": f"Product {index}"}
        for index in range(1, 18)
    ]

    pages = catalog_image.render_catalog_images([("Telecom", products)], "en")

    assert len(pages) == 2
    assert calls == [(15, 17), (2, 17)]


def test_catalogue_pagination_limits_products_and_repeats_category():
    from bot.catalog_image import _paginate_catalog_groups

    products = [
        {"id": index, "name": f"Product {index}"}
        for index in range(1, 18)
    ]

    pages = _paginate_catalog_groups([("Telecom", products)])

    assert [sum(len(items) for _, items in page) for page in pages] == [15, 2]
    assert all(category == "Telecom" for page in pages for category, _ in page)
    assert [
        product["id"]
        for page in pages
        for _, items in page
        for product in items
    ] == list(range(1, 18))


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


def test_ethio_telecom_field_autofills_only_matching_saved_number():
    from bot.handlers import _autofill_product_answers, _autofilled_product_keys

    fields = [{"key": "recipient", "type": "ethio_telecom_phone_number"}]

    valid_data = {"phone_number": "+251911111111"}
    answers = _autofill_product_answers(fields, {}, valid_data)
    assert answers == {"recipient": "+251911111111"}
    assert _autofilled_product_keys(fields, valid_data) == ["recipient"]

    safaricom_data = {"phone_number": "+251711111111"}
    answers = _autofill_product_answers(fields, {}, safaricom_data)
    assert answers == {}
    assert _autofilled_product_keys(fields, safaricom_data) == []


def test_safaricom_field_autofills_only_matching_saved_number():
    from bot.handlers import _autofill_product_answers, _autofilled_product_keys

    fields = [{"key": "recipient", "type": "safaricom_phone_number"}]

    valid_data = {"phone_number": "+251711111111"}
    assert _autofill_product_answers(fields, {}, valid_data) == {
        "recipient": "+251711111111"
    }
    assert _autofilled_product_keys(fields, valid_data) == ["recipient"]

    ethio_data = {"phone_number": "+251911111111"}
    assert _autofill_product_answers(fields, {}, ethio_data) == {}
    assert _autofilled_product_keys(fields, ethio_data) == []


def test_ethio_and_safaricom_fields_autofill_from_matching_generic_number():
    from bot.handlers import _autofill_product_answers, _autofilled_product_keys

    fields = [
        {"key": "ethio", "type": "ethio_telecom_phone_number"},
        {"key": "safaricom", "type": "safaricom_phone_number"},
    ]

    ethio_data = {"phone_number": "+251911111111"}
    assert _autofill_product_answers(fields, {}, ethio_data) == {
        "ethio": "+251911111111"
    }
    assert _autofilled_product_keys(fields, ethio_data) == ["ethio"]

    safaricom_data = {"phone_number": "+251711111111"}
    assert _autofill_product_answers(fields, {}, safaricom_data) == {
        "safaricom": "+251711111111"
    }
    assert _autofilled_product_keys(fields, safaricom_data) == ["safaricom"]


def test_profile_phone_autofills_only_matching_carrier_field():
    from bot.handlers import _autofill_product_answers, _autofilled_product_keys

    fields = [
        {"key": "ethio", "type": "ethio_telecom_phone_number"},
        {"key": "safaricom", "type": "safaricom_phone_number"},
    ]

    ethio_profile = {"phone_number": "+251911111111"}
    assert _autofill_product_answers(
        fields, {}, ethio_profile, source="profile"
    ) == {"ethio": "+251911111111"}
    assert _autofilled_product_keys(
        fields, ethio_profile, source="profile"
    ) == ["ethio"]

    safaricom_profile = {"phone_number": "+251711111111"}
    assert _autofill_product_answers(
        fields, {}, safaricom_profile, source="profile"
    ) == {"safaricom": "+251711111111"}
    assert _autofilled_product_keys(
        fields, safaricom_profile, source="profile"
    ) == ["safaricom"]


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


@pytest.mark.parametrize(
    ("field_type", "invalid_value"),
    [
        ("bep20_address", "6566"),
        ("polygon_address", "not-a-wallet-address"),
    ],
)
def test_checkout_rejects_invalid_crypto_addresses(
    monkeypatch, field_type, invalid_value
):
    from types import SimpleNamespace

    from bot import handlers

    responses = []

    async def fake_lang(store, user_id):
        return "en"

    async def fake_start_fields(target, state, lang):
        raise AssertionError("Invalid address must not advance checkout")

    class FakeMessage:
        text = invalid_value
        from_user = SimpleNamespace(id=12345)

        async def answer(self, text):
            responses.append(text)

    monkeypatch.setattr(handlers, "_lang", fake_lang)
    monkeypatch.setattr(handlers, "_start_product_fields", fake_start_fields)

    state = FakeState({
        "fields": [{"key": "wallet", "type": field_type}],
        "index": 0,
        "answers": {},
    })

    asyncio.run(handlers.got_field(FakeMessage(), state, object()))

    assert state.data["index"] == 0
    assert state.data["answers"] == {}
    assert responses == [t("en", "crypto_address_invalid")]


@pytest.mark.parametrize(
    "field_type",
    ["bep20_address", "polygon_address"],
)
def test_checkout_accepts_valid_crypto_addresses(monkeypatch, field_type):
    from types import SimpleNamespace

    from bot import handlers

    address = "0x" + "a" * 40
    started = []

    async def fake_lang(store, user_id):
        return "en"

    async def fake_start_fields(target, state, lang):
        started.append(True)

    class FakeMessage:
        text = address
        from_user = SimpleNamespace(id=12345)

        async def answer(self, text):
            raise AssertionError(f"Unexpected validation error: {text}")

    monkeypatch.setattr(handlers, "_lang", fake_lang)
    monkeypatch.setattr(handlers, "_start_product_fields", fake_start_fields)

    state = FakeState({
        "fields": [{"key": "wallet", "type": field_type}],
        "index": 0,
        "answers": {},
    })

    asyncio.run(handlers.got_field(FakeMessage(), state, object()))

    assert state.data["index"] == 1
    assert state.data["answers"] == {"wallet": address}
    assert started == [True]


@pytest.mark.parametrize("skip_token", ["#", "*"])
def test_optional_product_fields_accept_only_hash_and_asterisk_as_skip(
    monkeypatch, skip_token
):
    from types import SimpleNamespace

    from bot import handlers

    async def fake_lang(store, user_id):
        return "en"

    async def fake_start_fields(target, state, lang):
        return None

    class FakeMessage:
        text = skip_token
        from_user = SimpleNamespace(id=12345)

        async def answer(self, text):
            raise AssertionError(f"Unexpected validation error: {text}")

    monkeypatch.setattr(handlers, "_lang", fake_lang)
    monkeypatch.setattr(handlers, "_start_product_fields", fake_start_fields)
    state = FakeState({
        "fields": [{"key": "optional_note", "required": False}],
        "index": 0,
        "answers": {},
    })

    asyncio.run(handlers.got_field(FakeMessage(), state, object()))

    assert state.data["index"] == 1
    assert state.data["answers"] == {}
    assert state.data["skipped_fields"] == ["optional_note"]


@pytest.mark.parametrize("skip_token", ["#", "*"])
def test_required_product_fields_reject_skip_tokens(monkeypatch, skip_token):
    from types import SimpleNamespace

    from bot import handlers

    responses = []

    async def fake_lang(store, user_id):
        return "en"

    class FakeMessage:
        text = skip_token
        from_user = SimpleNamespace(id=12345)

        async def answer(self, text):
            responses.append(text)

    monkeypatch.setattr(handlers, "_lang", fake_lang)
    state = FakeState({
        "fields": [{"key": "required_note", "required": True}],
        "index": 0,
        "answers": {},
    })

    asyncio.run(handlers.got_field(FakeMessage(), state, object()))

    assert state.data["index"] == 0
    assert state.data["answers"] == {}
    assert responses == [t("en", "field_invalid")]


@pytest.mark.parametrize("ordinary_value", ["-", "--"])
def test_optional_product_fields_do_not_treat_hyphens_as_skip(
    monkeypatch, ordinary_value
):
    from types import SimpleNamespace

    from bot import handlers

    async def fake_lang(store, user_id):
        return "en"

    async def fake_start_fields(target, state, lang):
        return None

    class FakeMessage:
        text = ordinary_value
        from_user = SimpleNamespace(id=12345)

        async def answer(self, text):
            raise AssertionError(f"Unexpected validation error: {text}")

    monkeypatch.setattr(handlers, "_lang", fake_lang)
    monkeypatch.setattr(handlers, "_start_product_fields", fake_start_fields)
    state = FakeState({
        "fields": [{"key": "optional_note", "required": False}],
        "index": 0,
        "answers": {},
    })

    asyncio.run(handlers.got_field(FakeMessage(), state, object()))

    assert state.data["index"] == 1
    assert state.data["answers"] == {"optional_note": ordinary_value}
    assert state.data["skipped_fields"] == []


@pytest.mark.parametrize(
    ("answers", "skipped_fields", "expected_index", "expected_prompt"),
    [
        ({"bep20": "0x" + "a" * 40}, [], 2, None),
        ({}, ["bep20"], 1, "polygon"),
    ],
)
def test_product_checkout_bep20_controls_polygon_prompt(
    monkeypatch, answers, skipped_fields, expected_index, expected_prompt
):
    from bot import handlers

    prompts = []
    confirmations = []

    async def fake_ask_field(target, lang, field):
        prompts.append(field["key"])

    async def fake_show_confirm(target, state, lang):
        confirmations.append(True)

    monkeypatch.setattr(handlers, "_ask_field", fake_ask_field)
    monkeypatch.setattr(handlers, "_show_confirm", fake_show_confirm)

    state = FakeState({
        "fields": [
            {"key": "bep20", "type": "bep20_address", "required": False},
            {"key": "polygon", "type": "polygon_address", "required": False},
        ],
        "answers": answers,
        "skipped_fields": skipped_fields,
    })

    asyncio.run(handlers._start_product_fields(object(), state, "en"))

    assert state.data["index"] == expected_index
    assert prompts == ([expected_prompt] if expected_prompt else [])
    assert bool(confirmations) is (expected_prompt is None)


@pytest.mark.parametrize(
    ("answers", "expected_network", "expected_skipped"),
    [
        ({"bep20": "0x" + "a" * 40}, "bep20", ["polygon"]),
        ({"polygon": "0x" + "b" * 40}, "polygon", ["bep20"]),
        (
            {
                "bep20": "0x" + "a" * 40,
                "polygon": "0x" + "b" * 40,
            },
            "bep20",
            [],
        ),
    ],
)
def test_usdt_checkout_uses_saved_crypto_address(
    monkeypatch, answers, expected_network, expected_skipped
):
    from bot import handlers

    prompts = []
    confirmations = []

    async def fake_ask_field(target, lang, field, **kwargs):
        prompts.append((field["key"], kwargs))

    async def fake_show_confirm(target, state, lang):
        confirmations.append(True)

    monkeypatch.setattr(handlers, "_ask_field", fake_ask_field)
    monkeypatch.setattr(handlers, "_show_confirm", fake_show_confirm)

    state = FakeState({
        "pricing_mode": "usdt",
        "fields": [
            {"key": "bep20", "type": "bep20_address", "required": False},
            {"key": "polygon", "type": "polygon_address", "required": False},
        ],
        "answers": answers,
        "skipped_fields": [],
    })

    asyncio.run(handlers._start_product_fields(object(), state, "en"))

    assert state.data["usdt_address_network"] == expected_network
    assert state.data["usdt_address_autoselected"] is True
    assert state.data["index"] == 2
    assert set(state.data["skipped_fields"]) == set(expected_skipped)
    assert prompts == []
    assert confirmations == [True]
    assert state.data["answers"] == answers


@pytest.mark.parametrize(
    ("saved_network", "expected_index", "expected_prompt", "expected_skipped"),
    [
        (None, 0, "bep20", ["polygon"]),
        ("polygon", 1, "polygon", ["bep20"]),
    ],
)
def test_usdt_checkout_requests_only_selected_network(
    monkeypatch, saved_network, expected_index, expected_prompt, expected_skipped
):
    from bot import handlers

    prompts = []

    async def fake_ask_field(target, lang, field, **kwargs):
        prompts.append((field["key"], kwargs))

    async def fake_show_confirm(target, state, lang):
        raise AssertionError("Checkout should request the selected address first")

    monkeypatch.setattr(handlers, "_ask_field", fake_ask_field)
    monkeypatch.setattr(handlers, "_show_confirm", fake_show_confirm)

    data = {
        "pricing_mode": "usdt",
        "fields": [
            {"key": "bep20", "type": "bep20_address", "required": False},
            {"key": "polygon", "type": "polygon_address", "required": False},
        ],
        "answers": {},
        "skipped_fields": [],
    }
    if saved_network:
        data["usdt_address_network"] = saved_network

    state = FakeState(data)

    asyncio.run(handlers._start_product_fields(object(), state, "en"))

    assert state.data["usdt_address_network"] == expected_prompt
    assert state.data["usdt_address_autoselected"] is False
    assert state.data["index"] == expected_index
    assert state.data["skipped_fields"] == expected_skipped
    assert len(prompts) == 1
    assert prompts[0][0] == expected_prompt
    assert prompts[0][1]["usdt_network"] == expected_prompt
    assert prompts[0][1]["allow_network_switch"] is True
