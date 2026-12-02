import asyncio

from bot.api import Backend


def test_preview_cart_reward_sends_expected_request(monkeypatch):
    backend = object.__new__(Backend)
    calls = []

    async def fake_request(method, path, **kwargs):
        calls.append((method, path, kwargs))
        return {"is_valid": True, "discount_amount": "10.00"}

    monkeypatch.setattr(backend, "_request", fake_request)

    result = asyncio.run(backend.preview_cart_reward(12345, "SAVE10"))

    assert result["is_valid"] is True
    assert calls == [
        (
            "POST",
            "/bot/cart/reward-preview",
            {"json": {"telegram_id": 12345, "reward_code": "SAVE10"}},
        )
    ]


def test_preview_order_reward_sends_expected_request(monkeypatch):
    backend = object.__new__(Backend)
    calls = []
    items = [
        {
            "product_id": "product-1",
            "quantity": 1,
            "customer_input": {"email": "customer@example.com"},
            "is_gift": False,
        }
    ]

    async def fake_request(method, path, **kwargs):
        calls.append((method, path, kwargs))
        return {"is_valid": True, "discount_amount": "10.00"}

    monkeypatch.setattr(backend, "_request", fake_request)

    result = asyncio.run(
        backend.preview_order_reward(12345, items, "SAVE10")
    )

    assert result["is_valid"] is True
    assert calls == [
        (
            "POST",
            "/bot/orders/reward-preview",
            {
                "json": {
                    "telegram_id": 12345,
                    "items": items,
                    "reward_code": "SAVE10",
                }
            },
        )
    ]


def test_create_order_includes_reward_code_when_supplied(monkeypatch):
    backend = object.__new__(Backend)
    calls = []

    async def fake_request(method, path, **kwargs):
        calls.append((method, path, kwargs))
        return {"id": "order-1"}

    monkeypatch.setattr(backend, "_request", fake_request)

    result = asyncio.run(
        backend.create_order(
            12345,
            "product-1",
            {"email": "customer@example.com"},
            reward_code="SAVE10",
        )
    )

    assert result["id"] == "order-1"
    assert calls == [
        (
            "POST",
            "/bot/orders",
            {
                "json": {
                    "telegram_id": 12345,
                    "items": [
                        {
                            "product_id": "product-1",
                            "quantity": 1,
                            "customer_input": {"email": "customer@example.com"},
                            "is_gift": False,
                        }
                    ],
                    "reward_code": "SAVE10",
                }
            },
        )
    ]


def test_create_order_omits_reward_code_when_not_supplied(monkeypatch):
    backend = object.__new__(Backend)
    calls = []

    async def fake_request(method, path, **kwargs):
        calls.append((method, path, kwargs))
        return {"id": "order-1"}

    monkeypatch.setattr(backend, "_request", fake_request)

    asyncio.run(backend.create_order(12345, "product-1", {}))

    payload = calls[0][2]["json"]
    assert "reward_code" not in payload

