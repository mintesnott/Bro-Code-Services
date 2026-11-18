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

    assert "buy:21" in available_callbacks
    assert "buy:22" not in unavailable_callbacks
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

    async def set_state(self, state):
        self.state = state


class FakeCall:
    def __init__(self, data):
        from types import SimpleNamespace

        self.data = data
        self.from_user = SimpleNamespace(id=12345)


def test_buy_stops_when_product_has_no_available_stock(monkeypatch):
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
    call = FakeCall("buy:17")

    asyncio.run(handlers.buy(call, state, object(), FakeBackend()))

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
        async def create_order(self, telegram_id, product_id, answers):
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
    call = FakeCall("confirm")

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
