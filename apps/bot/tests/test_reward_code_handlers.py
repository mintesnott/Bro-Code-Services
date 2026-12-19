import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from aiogram.types import Message, User

from bot import handlers


class FakeState:
    def __init__(self):
        self.data = {}
        self.state = None

    async def update_data(self, **kwargs):
        self.data.update(kwargs)

    async def get_data(self):
        return dict(self.data)

    async def set_state(self, state):
        self.state = state

    async def clear(self):
        self.data.clear()
        self.state = None


def make_message(text):
    return SimpleNamespace(
        from_user=User(id=12345, is_bot=False, first_name="Test"),
        text=text,
        answer=AsyncMock(),
    )


def test_cart_reward_code_valid_preview_is_stored(monkeypatch):
    async def run():
        state = FakeState()
        message = make_message("  SAVE10  ")
        backend = SimpleNamespace(
            upsert_customer=AsyncMock(),
            preview_cart_reward=AsyncMock(return_value={
                "is_valid": True,
                "subtotal_amount": "100.00",
                "eligible_subtotal_amount": "100.00",
                "discount_amount": "10.00",
                "total_amount": "90.00",
                "currency": "ETB",
            }),
        )
        store = object()
        refresh_cart = AsyncMock()

        monkeypatch.setattr(handlers, "_lang", AsyncMock(return_value="en"))
        monkeypatch.setattr(handlers, "_ensure_customer", AsyncMock())
        monkeypatch.setattr(handlers, "show_cart", refresh_cart)

        await handlers.cart_reward_code_message(
            message, state, store, backend
        )

        backend.preview_cart_reward.assert_awaited_once_with(12345, "SAVE10")
        assert state.data["cart_reward_code"] == "SAVE10"
        assert state.data["cart_reward_preview"]["is_valid"] is True
        assert state.state is None
        refresh_cart.assert_awaited_once()

    asyncio.run(run())


def test_cart_reward_code_invalid_preview_is_not_stored(monkeypatch):
    async def run():
        state = FakeState()
        message = make_message("INVALID")
        backend = SimpleNamespace(
            upsert_customer=AsyncMock(),
            preview_cart_reward=AsyncMock(return_value={
                "is_valid": False,
                "message": "This code is not valid.",
            }),
        )
        store = object()
        refresh_cart = AsyncMock()

        monkeypatch.setattr(handlers, "_lang", AsyncMock(return_value="en"))
        monkeypatch.setattr(handlers, "_ensure_customer", AsyncMock())
        monkeypatch.setattr(handlers, "show_cart", refresh_cart)
        monkeypatch.setattr(
            handlers, "t",
            lambda lang, key, **kwargs: f"{key}: {kwargs.get('message', '')}",
        )

        await handlers.cart_reward_code_message(
            message, state, store, backend
        )

        backend.preview_cart_reward.assert_awaited_once_with(12345, "INVALID")
        assert "cart_reward_code" not in state.data
        assert "cart_reward_preview" not in state.data
        assert state.state is None
        message.answer.assert_awaited_once()
        refresh_cart.assert_awaited_once()

    asyncio.run(run())


def test_cart_reward_remove_clears_code_and_preview(monkeypatch):
    async def run():
        state = FakeState()
        state.data = {
            "cart_reward_code": "SAVE10",
            "cart_reward_preview": {"is_valid": True},
        }
        call = SimpleNamespace(
            from_user=User(id=12345, is_bot=False, first_name="Test"),
        )
        backend = SimpleNamespace()
        store = object()
        refresh_cart = AsyncMock()

        monkeypatch.setattr(handlers, "_lang", AsyncMock(return_value="en"))
        monkeypatch.setattr(handlers, "show_cart", refresh_cart)

        await handlers.cart_reward_remove_callback(
            call, state, store, backend
        )

        assert state.data["cart_reward_code"] is None
        assert state.data["cart_reward_preview"] is None
        assert state.state is None
        refresh_cart.assert_awaited_once_with(
            call, "en", backend, 12345, state=state
        )

    asyncio.run(run())


def test_cart_quantity_change_clears_reward_preview(monkeypatch):
    async def run():
        state = FakeState()
        state.data = {
            "cart_reward_code": "SAVE10",
            "cart_reward_preview": {"is_valid": True},
        }
        call = SimpleNamespace(
            from_user=User(id=12345, is_bot=False, first_name="Test"),
            data="cartinc:item-1",
        )
        backend = SimpleNamespace(
            upsert_customer=AsyncMock(),
            cart=AsyncMock(return_value={
                "items": [{"id": "item-1", "quantity": 1}],
            }),
            update_cart_item=AsyncMock(),
        )
        store = object()
        refresh_cart = AsyncMock()

        monkeypatch.setattr(handlers, "_lang", AsyncMock(return_value="en"))
        monkeypatch.setattr(handlers, "_ensure_customer", AsyncMock())
        monkeypatch.setattr(handlers, "show_cart", refresh_cart)

        await handlers.cart_quantity_callback(
            call, state, store, backend
        )

        backend.update_cart_item.assert_awaited_once_with(
            12345, "item-1", quantity=2
        )
        assert state.data["cart_reward_code"] is None
        assert state.data["cart_reward_preview"] is None
        refresh_cart.assert_awaited_once()

    asyncio.run(run())


def test_cart_item_removal_clears_reward_preview(monkeypatch):
    async def run():
        state = FakeState()
        state.data = {
            "cart_reward_code": "SAVE10",
            "cart_reward_preview": {"is_valid": True},
        }
        call = SimpleNamespace(
            from_user=User(id=12345, is_bot=False, first_name="Test"),
            data="cartdel:item-1",
        )
        backend = SimpleNamespace(
            upsert_customer=AsyncMock(),
            remove_cart_item=AsyncMock(),
        )
        store = object()
        refresh_cart = AsyncMock()

        monkeypatch.setattr(handlers, "_lang", AsyncMock(return_value="en"))
        monkeypatch.setattr(handlers, "_ensure_customer", AsyncMock())
        monkeypatch.setattr(handlers, "show_cart", refresh_cart)

        await handlers.cart_remove_callback(call, state, store, backend)

        backend.remove_cart_item.assert_awaited_once_with(12345, "item-1")
        assert state.data["cart_reward_code"] is None
        assert state.data["cart_reward_preview"] is None
        refresh_cart.assert_awaited_once()

    asyncio.run(run())


def test_cart_checkout_reward_rejection_preserves_cart_and_shows_reason(monkeypatch):
    async def run():
        state = FakeState()
        state.data = {
            "cart_reward_code": "SAVE10",
            "cart_reward_preview": {"is_valid": True},
            "cart_items_snapshot": ["keep-this"],
        }
        message = MagicMock(spec=Message)
        message.answer = AsyncMock()
        call = SimpleNamespace(
            from_user=User(id=12345, is_bot=False, first_name="Test"),
            message=message,
        )
        backend = SimpleNamespace(
            upsert_customer=AsyncMock(),
            checkout_cart=AsyncMock(
                side_effect=handlers.BackendError(
                    422, "reward_unavailable", "Reward is no longer available"
                )
            ),
        )

        monkeypatch.setattr(handlers, "_lang", AsyncMock(return_value="en"))
        monkeypatch.setattr(handlers, "_ensure_customer", AsyncMock())
        refresh_cart = AsyncMock()
        monkeypatch.setattr(handlers, "show_cart", refresh_cart)
        monkeypatch.setattr(
            handlers, "t",
            lambda lang, key, **kwargs: f"{key}: {kwargs.get('message', '')}",
        )

        await handlers.cart_checkout_callback(
            call, state, object(), backend, object(), object()
        )

        backend.checkout_cart.assert_awaited_once_with(
            12345, reward_code="SAVE10"
        )
        assert state.data["cart_reward_code"] is None
        assert state.data["cart_reward_preview"] is None
        assert state.data["cart_items_snapshot"] == ["keep-this"]
        refresh_cart.assert_awaited_once()
        message.answer.assert_awaited_once()
        assert "Reward is no longer available" not in message.answer.await_args.args[0]
        assert "reward_code_unavailable" in message.answer.await_args.args[0]

    asyncio.run(run())

def test_cart_checkout_success_submits_reward_and_creates_order(monkeypatch):
    async def run():
        state = FakeState()
        state.data = {
            "cart_reward_code": "SAVE10",
            "cart_reward_preview": {"is_valid": True},
        }
        call = SimpleNamespace(
            from_user=User(id=12345, is_bot=False, first_name="Test"),
        )
        order = {
            "order_number": "BC-TEST-001",
            "status": "pending",
            "payment_accounts": ["test-account"],
        }
        backend = SimpleNamespace(
            upsert_customer=AsyncMock(),
            checkout_cart=AsyncMock(return_value=order),
        )
        store = SimpleNamespace(watch=AsyncMock())
        bot = object()
        settings = object()
        send = AsyncMock()
        publish_order = AsyncMock()

        monkeypatch.setattr(handlers, "_lang", AsyncMock(return_value="en"))
        monkeypatch.setattr(handlers, "_ensure_customer", AsyncMock())
        monkeypatch.setattr(handlers, "_send", send)
        monkeypatch.setattr(handlers, "state_key", lambda status, _: status)
        monkeypatch.setattr(handlers, "_methods", lambda accounts: ["test-method"])
        monkeypatch.setattr(handlers.kb, "methods_kb", lambda *args: "payment-keyboard")
        monkeypatch.setattr(handlers.logs, "publish_order", publish_order)

        await handlers.cart_checkout_callback(
            call, state, store, backend, settings, bot
        )

        backend.checkout_cart.assert_awaited_once_with(
            12345, reward_code="SAVE10"
        )
        assert state.data == {}
        assert state.state is None
        store.watch.assert_awaited_once_with(
            "BC-TEST-001", 12345, "pending"
        )
        publish_order.assert_awaited_once_with(
            bot, settings, "pending", order, 12345
        )
        send.assert_awaited_once()

    asyncio.run(run())


def test_show_cart_displays_reward_preview_and_applied_keyboard(monkeypatch):
    async def run():
        state = FakeState()
        state.data = {
            "cart_reward_code": "SAVE10",
            "cart_reward_preview": {
                "is_valid": True,
                "subtotal_amount": "100.00",
                "eligible_subtotal_amount": "80.00",
                "discount_amount": "8.00",
                "total_amount": "92.00",
                "currency": "ETB",
            },
        }
        target = object()
        items = [{
            "id": "item-1",
            "product_name": "Test Product",
            "quantity": 1,
            "unit_price": "100.00",
            "currency": "ETB",
        }]
        backend = SimpleNamespace(
            cart=AsyncMock(return_value={
                "items": items,
                "subtotal_amount": "100.00",
                "currency": "ETB",
            }),
        )
        send = AsyncMock()
        cart_keyboard = object()
        keyboard_builder = lambda lang, cart_items, reward_applied=False: (
            cart_keyboard if reward_applied else None
        )

        monkeypatch.setattr(handlers, "_send", send)
        monkeypatch.setattr(handlers.kb, "cart_kb", keyboard_builder)
        monkeypatch.setattr(
            handlers, "t",
            lambda lang, key, **kwargs: (
                f"Reward: subtotal={kwargs['subtotal']}, "
                f"eligible={kwargs['eligible']}, "
                f"discount={kwargs['discount']}, "
                f"total={kwargs['total']} {kwargs['currency']}"
                if key == "cart_reward_preview"
                else f"{key}: {kwargs.get('items', '')}"
            ),
        )

        await handlers.show_cart(
            target, "en", backend, 12345, state=state
        )

        backend.cart.assert_awaited_once_with(12345)
        send.assert_awaited_once()
        args = send.await_args.args
        assert args[0] is target
        assert "Reward: subtotal=100.00" in args[1]
        assert "eligible=80.00" in args[1]
        assert "discount=8.00" in args[1]
        assert "total=92.00 ETB" in args[1]
        assert args[2] is cart_keyboard

    asyncio.run(run())


def test_buy_now_reward_rejection_preserves_purchase_and_shows_reason(monkeypatch):
    async def run():
        state = FakeState()
        state.data = {
            "product_id": 77,
            "product_name": "Test Product",
            "price": 250,
            "fields": [],
            "answers": {},
            "buy_now_reward_code": "SAVE10",
            "buy_now_reward_preview": {"is_valid": True},
            "is_gift": False,
        }
        message = MagicMock(spec=Message)
        message.answer = AsyncMock()
        call = SimpleNamespace(
            from_user=User(id=12345, is_bot=False, first_name="Test"),
            message=message,
            data="purchase:now",
        )
        backend = SimpleNamespace(
            create_order=AsyncMock(
                side_effect=handlers.BackendError(
                    422, "reward_unavailable", "Reward is no longer available"
                )
            ),
        )

        monkeypatch.setattr(handlers, "_lang", AsyncMock(return_value="en"))
        monkeypatch.setattr(handlers, "_ensure_customer", AsyncMock())
        refresh_confirmation = AsyncMock()
        monkeypatch.setattr(handlers, "_show_confirm", refresh_confirmation)
        monkeypatch.setattr(
            handlers,
            "t",
            lambda lang, key, **kwargs: f"{key}: {kwargs.get('message', '')}",
        )

        await handlers.confirm(
            call, state, object(), backend, object(), object()
        )

        backend.create_order.assert_awaited_once()
        assert state.data["product_id"] == 77
        assert state.data["product_name"] == "Test Product"
        assert state.data["answers"] == {}
        assert state.data["buy_now_reward_code"] is None
        assert state.data["buy_now_reward_preview"] is None
        refresh_confirmation.assert_awaited_once_with(call, state, "en")
        message.answer.assert_awaited_once()
        assert "Reward is no longer available" not in message.answer.await_args.args[0]
        assert "reward_code_unavailable" in message.answer.await_args.args[0]

    asyncio.run(run())

def test_buy_now_reward_code_valid_preview_is_stored(monkeypatch):
    async def run():
        state = FakeState()
        state.data = {
            "product_id": 77,
            "answers": {"email": "test@example.com"},
            "is_gift": False,
        }
        message = make_message("  SAVE10  ")
        preview = {
            "is_valid": True,
            "discount_amount": "10.00",
            "total_amount": "90.00",
        }
        backend = SimpleNamespace(
            upsert_customer=AsyncMock(),
            preview_order_reward=AsyncMock(return_value=preview),
        )
        refresh_confirmation = AsyncMock()

        monkeypatch.setattr(handlers, "_lang", AsyncMock(return_value="en"))
        monkeypatch.setattr(handlers, "_ensure_customer", AsyncMock())
        monkeypatch.setattr(handlers, "_show_confirm", refresh_confirmation)

        await handlers.buy_now_reward_code_message(
            message, state, object(), backend
        )

        backend.preview_order_reward.assert_awaited_once_with(
            12345,
            [{
                "product_id": 77,
                "quantity": 1,
                "customer_input": {"email": "test@example.com"},
                "is_gift": False,
            }],
            "SAVE10",
        )
        assert state.data["buy_now_reward_code"] == "SAVE10"
        assert state.data["buy_now_reward_preview"] == preview
        assert state.state is None
        refresh_confirmation.assert_awaited_once_with(message, state, "en")
        message.answer.assert_not_awaited()

    asyncio.run(run())


def test_buy_now_reward_code_invalid_preview_is_not_stored(monkeypatch):
    async def run():
        state = FakeState()
        state.data = {
            "product_id": 77,
            "product_name": "Test Product",
            "answers": {},
            "is_gift": False,
        }
        message = make_message("INVALID")
        backend = SimpleNamespace(
            upsert_customer=AsyncMock(),
            preview_order_reward=AsyncMock(return_value={
                "is_valid": False,
                "message": "This code is not valid.",
            }),
        )
        refresh_confirmation = AsyncMock()

        monkeypatch.setattr(handlers, "_lang", AsyncMock(return_value="en"))
        monkeypatch.setattr(handlers, "_ensure_customer", AsyncMock())
        monkeypatch.setattr(handlers, "_show_confirm", refresh_confirmation)
        monkeypatch.setattr(
            handlers,
            "t",
            lambda lang, key, **kwargs: f"{key}: {kwargs.get('message', '')}",
        )

        await handlers.buy_now_reward_code_message(
            message, state, object(), backend
        )

        backend.preview_order_reward.assert_awaited_once()
        assert "buy_now_reward_code" not in state.data
        assert "buy_now_reward_preview" not in state.data
        assert state.data["product_id"] == 77
        assert state.data["product_name"] == "Test Product"
        assert state.data["answers"] == {}
        assert state.state is None
        message.answer.assert_awaited_once()
        assert "This code is not valid." in message.answer.await_args.args[0]
        refresh_confirmation.assert_awaited_once_with(message, state, "en")

    asyncio.run(run())


def test_buy_now_reward_code_backend_error_preserves_purchase(monkeypatch):
    async def run():
        state = FakeState()
        state.state = handlers.Flow.buy_now_reward_code
        state.data = {
            "product_id": 77,
            "product_name": "Test Product",
            "answers": {},
            "is_gift": False,
        }
        message = make_message("SAVE10")
        backend = SimpleNamespace(
            upsert_customer=AsyncMock(),
            preview_order_reward=AsyncMock(
                side_effect=handlers.BackendError(
                    503, "service_unavailable", "Backend unavailable"
                )
            ),
        )
        show_error = AsyncMock()

        monkeypatch.setattr(handlers, "_lang", AsyncMock(return_value="en"))
        monkeypatch.setattr(handlers, "_ensure_customer", AsyncMock())
        monkeypatch.setattr(handlers, "_error", show_error)

        await handlers.buy_now_reward_code_message(
            message, state, object(), backend
        )

        backend.preview_order_reward.assert_awaited_once()
        assert state.data["product_id"] == 77
        assert state.data["product_name"] == "Test Product"
        assert state.data["answers"] == {}
        assert "buy_now_reward_code" not in state.data
        assert "buy_now_reward_preview" not in state.data
        assert state.state == handlers.Flow.buy_now_reward_code
        show_error.assert_awaited_once_with(
            message, "en", backend.preview_order_reward.side_effect
        )

    asyncio.run(run())
