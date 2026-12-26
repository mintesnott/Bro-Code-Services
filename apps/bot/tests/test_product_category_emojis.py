from types import SimpleNamespace
from unittest.mock import AsyncMock

from bot import handlers
from bot.api import BackendError
from bot.visual import custom_emoji


def test_product_card_displays_main_and_parent_category_emojis(monkeypatch):
    async def run():
        product = {
            "id": "product-1",
            "name": "5 Birr Daily",
            "category_id": "limited-id",
            "description": "Daily package",
            "price": "5.00",
            "available_quantity": 10,
        }
        backend = SimpleNamespace(
            product=AsyncMock(return_value=product),
            category=AsyncMock(
                side_effect=[
                    {"name": "Limited", "parent_id": "ethio-id"},
                    {"name": "Ethio Telecom", "parent_id": None},
                ]
            ),
        )
        captured = {}

        async def fake_send(target, message, markup=None):
            captured["message"] = message

        monkeypatch.setattr(handlers, "_send", fake_send)

        await handlers._show_product_card(
            SimpleNamespace(),
            "en",
            backend,
            "product-1",
        )

        expected = custom_emoji("phone") + custom_emoji("limited")
        assert expected in captured["message"]
        assert backend.category.await_count == 2

    import asyncio
    asyncio.run(run())


def test_product_card_uses_available_category_emoji_without_parent(monkeypatch):
    async def run():
        product = {
            "id": "product-2",
            "name": "5 Birr",
            "category_id": "safaricom-id",
            "description": "Bundle",
            "price": "5.00",
            "available_quantity": 10,
        }
        backend = SimpleNamespace(
            product=AsyncMock(return_value=product),
            category=AsyncMock(
                return_value={"name": "Safaricom", "parent_id": None}
            ),
        )
        captured = {}

        async def fake_send(target, message, markup=None):
            captured["message"] = message

        monkeypatch.setattr(handlers, "_send", fake_send)

        await handlers._show_product_card(
            SimpleNamespace(),
            "en",
            backend,
            "product-2",
        )

        assert custom_emoji("data") in captured["message"]
        assert backend.category.await_count == 1

    import asyncio
    asyncio.run(run())


def test_product_card_keeps_category_emoji_when_parent_lookup_fails(monkeypatch):
    async def run():
        product = {
            "id": "product-3",
            "name": "5 Birr Daily",
            "category_id": "limited-id",
            "description": "Daily package",
            "price": "5.00",
            "available_quantity": 10,
        }
        backend = SimpleNamespace(
            product=AsyncMock(return_value=product),
            category=AsyncMock(
                side_effect=[
                    {"name": "Limited", "parent_id": "ethio-id"},
                    BackendError(500, "test_error", "Parent lookup failed"),
                ]
            ),
        )
        captured = {}

        async def fake_send(target, message, markup=None):
            captured["message"] = message

        monkeypatch.setattr(handlers, "_send", fake_send)

        await handlers._show_product_card(
            SimpleNamespace(),
            "en",
            backend,
            "product-3",
        )

        name_line = next(
            line for line in captured["message"].splitlines()
            if "5 Birr Daily" in line
        )
        assert custom_emoji("limited") in name_line
        assert custom_emoji("products") not in name_line
        assert backend.category.await_count == 2

    import asyncio
    asyncio.run(run())
