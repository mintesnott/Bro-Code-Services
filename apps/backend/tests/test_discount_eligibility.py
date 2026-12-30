import hashlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import Category, Customer, Product
from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
    RewardType,
)
from tests.helpers import API, register_customer


async def _create_discount_claim(
    db,
    telegram_id,
    *,
    reward_type=RewardType.PERCENTAGE,
    reward_value="50.00",
    eligible_products=None,
    minimum_purchase_amount=None,
    code="TEST-DISCOUNT",
):
    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == telegram_id)
    )
    assert customer is not None

    now = datetime.now(UTC)
    campaign = RewardCampaign(
        name=f"Discount {code}",
        campaign_type=CampaignType.DISCOUNT,
        reward_type=reward_type,
        reward_value=Decimal(reward_value),
        reward_cost=Decimal("0.00"),
        currency="ETB",
        max_discount_amount=None,
        minimum_purchase_amount=(
            Decimal(minimum_purchase_amount)
            if minimum_purchase_amount is not None
            else None
        ),
        minimum_paid_orders=0,
        referrals_required=1,
        budget_limit=Decimal("1000.00"),
        reserved_budget=Decimal("100.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=30),
        is_active=True,
        eligible_products=eligible_products or [],
    )
    db.add(campaign)
    await db.flush()

    claim = RewardClaim(
        campaign_id=campaign.id,
        customer_id=customer.id,
        code_hash=hashlib.sha256(code.encode("utf-8")).hexdigest(),
        status=RewardClaimStatus.RESERVED,
        reserved_cost=Decimal("100.00"),
        actual_cost=Decimal("0.00"),
        claimed_at=now,
        expires_at=now + timedelta(days=7),
    )
    db.add(claim)
    await db.commit()
    return code


async def _place_discounted_order(
    client, bot_h, telegram_id, items, reward_code
):
    return await client.post(
        f"{API}/bot/orders",
        headers=bot_h,
        json={
            "telegram_id": telegram_id,
            "items": items,
            "reward_code": reward_code,
        },
    )


def _order_item(product_id, quantity=1):
    return {
        "product_id": str(product_id),
        "quantity": quantity,
        "customer_input": {"phone_number": "0911000000"},
    }


@pytest.mark.asyncio
async def test_percentage_discount_applies_only_to_eligible_products(
    client, bot_h, db, catalog
):
    await register_customer(client, bot_h, 7101)
    code = await _create_discount_claim(
        db,
        7101,
        eligible_products=[catalog.p5],
    )

    response = await _place_discounted_order(
        client,
        bot_h,
        7101,
        [
            _order_item(catalog.p5.id, quantity=2),
            _order_item(catalog.p10.id),
        ],
        code,
    )

    assert response.status_code == 201, response.text
    order = response.json()
    assert Decimal(order["subtotal_amount"]) == Decimal("20.00")
    assert Decimal(order["discount_amount"]) == Decimal("5.00")
    assert Decimal(order["total_amount"]) == Decimal("15.00")


@pytest.mark.asyncio
async def test_fixed_discount_is_capped_by_eligible_subtotal(
    client, bot_h, db, catalog
):
    await register_customer(client, bot_h, 7102)
    code = await _create_discount_claim(
        db,
        7102,
        reward_type=RewardType.FIXED_AMOUNT,
        reward_value="15.00",
        eligible_products=[catalog.p5],
    )

    response = await _place_discounted_order(
        client,
        bot_h,
        7102,
        [
            _order_item(catalog.p5.id),
            _order_item(catalog.p10.id),
        ],
        code,
    )

    assert response.status_code == 201, response.text
    order = response.json()
    assert Decimal(order["subtotal_amount"]) == Decimal("15.00")
    assert Decimal(order["discount_amount"]) == Decimal("5.00")
    assert Decimal(order["total_amount"]) == Decimal("10.00")


@pytest.mark.asyncio
async def test_minimum_purchase_uses_eligible_subtotal_only(
    client, bot_h, db, catalog
):
    await register_customer(client, bot_h, 7103)
    code = await _create_discount_claim(
        db,
        7103,
        eligible_products=[catalog.p5],
        minimum_purchase_amount="15.00",
    )

    response = await _place_discounted_order(
        client,
        bot_h,
        7103,
        [
            _order_item(catalog.p5.id),
            _order_item(catalog.p10.id),
        ],
        code,
    )

    assert response.status_code == 422
    assert "minimum purchase" in response.text.lower()


@pytest.mark.asyncio
async def test_discount_rejected_when_order_has_no_eligible_products(
    client, bot_h, db, catalog
):
    await register_customer(client, bot_h, 7104)
    code = await _create_discount_claim(
        db,
        7104,
        eligible_products=[catalog.p5],
    )

    response = await _place_discounted_order(
        client,
        bot_h,
        7104,
        [_order_item(catalog.p10.id)],
        code,
    )

    assert response.status_code == 422
    assert "does not apply" in response.text.lower()


@pytest.mark.asyncio
async def test_empty_eligible_products_means_all_products(
    client, bot_h, db, catalog
):
    await register_customer(client, bot_h, 7105)
    code = await _create_discount_claim(
        db,
        7105,
        reward_value="50.00",
        eligible_products=[],
    )

    response = await _place_discounted_order(
        client,
        bot_h,
        7105,
        [
            _order_item(catalog.p5.id),
            _order_item(catalog.p10.id),
        ],
        code,
    )

    assert response.status_code == 201, response.text
    order = response.json()
    assert Decimal(order["subtotal_amount"]) == Decimal("15.00")
    assert Decimal(order["discount_amount"]) == Decimal("7.50")
    assert Decimal(order["total_amount"]) == Decimal("7.50")


@pytest.mark.asyncio
async def test_cart_reward_preview_calculates_discount_without_mutating_claim(
    client, bot_h, db, catalog
):
    await register_customer(client, bot_h, 7101)
    code = await _create_discount_claim(db, 7101, code="PREVIEW-VALID")

    added = await client.post(
        f"{API}/bot/cart/items",
        params={"telegram_id": 7101},
        headers=bot_h,
        json={
            "product_id": str(catalog.p5.id),
            "quantity": 2,
            "customer_input": {"phone_number": "0911000001"},
        },
    )
    assert added.status_code == 201, added.text

    response = await client.post(
        f"{API}/bot/cart/reward-preview",
        headers=bot_h,
        json={"telegram_id": 7101, "reward_code": code},
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["is_valid"] is True
    assert result["provisional"] is True
    assert Decimal(result["subtotal_amount"]) == Decimal("10.00")
    assert Decimal(result["eligible_subtotal_amount"]) == Decimal("10.00")
    assert Decimal(result["discount_amount"]) == Decimal("5.00")
    assert Decimal(result["total_amount"]) == Decimal("5.00")

    claim = await db.scalar(
        select(RewardClaim).where(
            RewardClaim.code_hash == hashlib.sha256(code.encode()).hexdigest()
        )
    )
    assert claim is not None
    assert claim.status == RewardClaimStatus.RESERVED
    assert claim.order_id is None
    assert claim.reserved_cost == Decimal("100.00")


@pytest.mark.asyncio
async def test_cart_reward_preview_does_not_disclose_claim_ownership(
    client, bot_h, db, catalog
):
    await register_customer(client, bot_h, 7101)
    await register_customer(client, bot_h, 7102)
    owned_code = await _create_discount_claim(
        db, 7101, code="PREVIEW-OTHER-CUSTOMER"
    )

    added = await client.post(
        f"{API}/bot/cart/items",
        params={"telegram_id": 7102},
        headers=bot_h,
        json={
            "product_id": str(catalog.p5.id),
            "quantity": 1,
            "customer_input": {"phone_number": "0911000002"},
        },
    )
    assert added.status_code == 201, added.text

    unknown = await client.post(
        f"{API}/bot/cart/reward-preview",
        headers=bot_h,
        json={"telegram_id": 7102, "reward_code": "UNKNOWN-PREVIEW-CODE"},
    )
    another_customer = await client.post(
        f"{API}/bot/cart/reward-preview",
        headers=bot_h,
        json={"telegram_id": 7102, "reward_code": owned_code},
    )

    assert unknown.status_code == another_customer.status_code == 200
    assert unknown.json()["is_valid"] is False
    assert another_customer.json()["is_valid"] is False
    assert unknown.json()["message"] == another_customer.json()["message"]
    assert Decimal(another_customer.json()["discount_amount"]) == Decimal("0.00")
    assert Decimal(another_customer.json()["total_amount"]) == Decimal("5.00")


@pytest.mark.asyncio
async def test_cart_reward_preview_rejects_empty_cart(client, bot_h):
    await register_customer(client, bot_h, 7101)

    response = await client.post(
        f"{API}/bot/cart/reward-preview",
        headers=bot_h,
        json={"telegram_id": 7101, "reward_code": "ANY-CODE"},
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_direct_order_reward_preview_calculates_discount_without_mutating_claim(
    client, bot_h, db, catalog
):
    await register_customer(client, bot_h, 7110)
    code = await _create_discount_claim(
        db,
        7110,
        eligible_products=[catalog.p5],
        code="DIRECT-PREVIEW-VALID",
    )

    response = await client.post(
        f"{API}/bot/orders/reward-preview",
        headers=bot_h,
        json={
            "telegram_id": 7110,
            "items": [_order_item(catalog.p5.id, quantity=2)],
            "reward_code": code,
        },
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["is_valid"] is True
    assert result["provisional"] is True
    assert Decimal(result["subtotal_amount"]) == Decimal("10.00")
    assert Decimal(result["eligible_subtotal_amount"]) == Decimal("10.00")
    assert Decimal(result["discount_amount"]) == Decimal("5.00")
    assert Decimal(result["total_amount"]) == Decimal("5.00")

    claim = await db.scalar(
        select(RewardClaim).where(
            RewardClaim.code_hash == hashlib.sha256(code.encode()).hexdigest()
        )
    )
    assert claim is not None
    assert claim.status == RewardClaimStatus.RESERVED
    assert claim.order_id is None
    assert claim.reserved_cost == Decimal("100.00")


@pytest.mark.asyncio
async def test_direct_order_reward_preview_returns_invalid_result_for_unknown_code(
    client, bot_h, db, catalog
):
    await register_customer(client, bot_h, 7111)

    response = await client.post(
        f"{API}/bot/orders/reward-preview",
        headers=bot_h,
        json={
            "telegram_id": 7111,
            "items": [_order_item(catalog.p5.id)],
            "reward_code": "UNKNOWN-DIRECT-PREVIEW",
        },
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["is_valid"] is False
    assert result["provisional"] is True
    assert Decimal(result["subtotal_amount"]) == Decimal("5.00")
    assert Decimal(result["discount_amount"]) == Decimal("0.00")
    assert Decimal(result["total_amount"]) == Decimal("5.00")

@pytest.mark.asyncio
async def test_checkout_returns_structured_error_for_unknown_reward_code(
    client, bot_h, catalog
):
    await register_customer(client, bot_h, 7199)

    response = await _place_discounted_order(
        client,
        bot_h,
        7199,
        [_order_item(catalog.p5.id)],
        "UNKNOWN-CHECKOUT-CODE",
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "reward_unavailable"
    assert response.json()["detail"]["message"] == (
        "Invalid or unavailable reward code."
    )


@pytest.mark.asyncio
async def test_admin_order_detail_includes_applied_discount_reward(
    client, bot_h, admin_h, db, catalog
):
    telegram_id = 7311
    code = "ADMIN-DETAIL-DISCOUNT"
    await register_customer(client, bot_h, telegram_id)
    await _create_discount_claim(db, telegram_id, code=code)

    order_response = await _place_discounted_order(
        client,
        bot_h,
        telegram_id,
        [_order_item(catalog.p5.id)],
        code,
    )
    assert order_response.status_code == 201, order_response.text
    order = order_response.json()

    detail_response = await client.get(
        f"{API}/admin/orders/{order['order_number']}",
        headers=admin_h,
    )
    assert detail_response.status_code == 200, detail_response.text

    detail = detail_response.json()
    reward = detail["applied_reward"]

    assert reward["campaign_name"] == f"Discount {code}"
    assert reward["campaign_type"] == "discount"
    assert reward["reward_type"] == "percentage"
    assert Decimal(reward["reward_value"]) == Decimal("50.00")
    assert reward["currency"] == "ETB"
    assert reward["claim_status"] == "reserved"
    assert Decimal(reward["reserved_cost"]) == Decimal("100.00")
    assert Decimal(reward["actual_cost"]) == Decimal("0.00")
    assert "code_hash" not in reward


@pytest.mark.asyncio
async def test_admin_order_detail_has_no_applied_reward_without_discount(
    client, bot_h, admin_h, catalog
):
    telegram_id = 7312
    await register_customer(client, bot_h, telegram_id)

    order_response = await client.post(
        f"{API}/bot/orders",
        headers=bot_h,
        json={
            "telegram_id": telegram_id,
            "items": [_order_item(catalog.p5.id)],
        },
    )
    assert order_response.status_code == 201, order_response.text
    order = order_response.json()

    detail_response = await client.get(
        f"{API}/admin/orders/{order['order_number']}",
        headers=admin_h,
    )
    assert detail_response.status_code == 200, detail_response.text
    assert detail_response.json()["applied_reward"] is None

async def _create_usdt_product(db):
    category = Category(name="USDT", slug="usdt")
    product = Product(
        category=category,
        name="USDT Test Product",
        pricing_mode="usdt",
        price=None,
        cost_price=None,
        usdt_rate=Decimal("150.000000"),
        currency="ETB",
        discount_percent=Decimal("0.00"),
        stock_quantity=Decimal("100.000000"),
        reserved_quantity=Decimal("0.000000"),
        input_fields=None,
    )
    db.add_all([category, product])
    await db.commit()
    await db.refresh(product)
    return product


def _usdt_order_item(product_id, amount="1.25"):
    return {
        "product_id": str(product_id),
        "quantity": 1,
        "usdt_amount": amount,
        "customer_input": {},
    }


@pytest.mark.asyncio
async def test_mixed_order_reward_discount_excludes_usdt_line(
    client, bot_h, db, catalog
):
    await register_customer(client, bot_h, 7401)
    usdt_product = await _create_usdt_product(db)
    code = await _create_discount_claim(db, 7401, code="MIXED-USDT-CHECKOUT")

    response = await _place_discounted_order(
        client,
        bot_h,
        7401,
        [
            _order_item(catalog.p5.id),
            _usdt_order_item(usdt_product.id),
        ],
        code,
    )

    assert response.status_code == 201, response.text
    order = response.json()
    assert Decimal(order["subtotal_amount"]) == Decimal("193.00")
    assert Decimal(order["discount_amount"]) == Decimal("2.50")
    assert Decimal(order["total_amount"]) == Decimal("190.50")


@pytest.mark.asyncio
async def test_usdt_only_order_rejects_reward_without_consuming_claim(
    client, bot_h, db
):
    await register_customer(client, bot_h, 7402)
    usdt_product = await _create_usdt_product(db)
    code = await _create_discount_claim(db, 7402, code="USDT-ONLY-CHECKOUT")

    response = await _place_discounted_order(
        client,
        bot_h,
        7402,
        [_usdt_order_item(usdt_product.id)],
        code,
    )

    assert response.status_code == 422, response.text
    claim = await db.scalar(
        select(RewardClaim).where(
            RewardClaim.code_hash == hashlib.sha256(code.encode()).hexdigest()
        )
    )
    assert claim is not None
    assert claim.status == RewardClaimStatus.RESERVED
    assert claim.order_id is None


@pytest.mark.asyncio
async def test_direct_order_reward_preview_excludes_usdt_from_mixed_cart(
    client, bot_h, db, catalog
):
    await register_customer(client, bot_h, 7403)
    usdt_product = await _create_usdt_product(db)
    code = await _create_discount_claim(db, 7403, code="MIXED-USDT-PREVIEW")

    response = await client.post(
        f"{API}/bot/orders/reward-preview",
        headers=bot_h,
        json={
            "telegram_id": 7403,
            "items": [
                _order_item(catalog.p5.id),
                _usdt_order_item(usdt_product.id),
            ],
            "reward_code": code,
        },
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["is_valid"] is True
    assert Decimal(result["subtotal_amount"]) == Decimal("193.00")
    assert Decimal(result["eligible_subtotal_amount"]) == Decimal("5.00")
    assert Decimal(result["discount_amount"]) == Decimal("2.50")
    assert Decimal(result["total_amount"]) == Decimal("190.50")


@pytest.mark.asyncio
async def test_usdt_only_direct_order_preview_returns_invalid_reward(
    client, bot_h, db
):
    await register_customer(client, bot_h, 7404)
    usdt_product = await _create_usdt_product(db)
    code = await _create_discount_claim(db, 7404, code="USDT-ONLY-PREVIEW")

    response = await client.post(
        f"{API}/bot/orders/reward-preview",
        headers=bot_h,
        json={
            "telegram_id": 7404,
            "items": [_usdt_order_item(usdt_product.id)],
            "reward_code": code,
        },
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["is_valid"] is False
    assert Decimal(result["subtotal_amount"]) == Decimal("188.00")
    assert Decimal(result["eligible_subtotal_amount"]) == Decimal("0.00")
    assert Decimal(result["discount_amount"]) == Decimal("0.00")
    assert Decimal(result["total_amount"]) == Decimal("188.00")


@pytest.mark.asyncio
async def test_cart_reward_preview_accepts_usdt_line_but_does_not_discount_it(
    client, bot_h, db, catalog
):
    await register_customer(client, bot_h, 7405)
    usdt_product = await _create_usdt_product(db)
    code = await _create_discount_claim(db, 7405, code="CART-MIXED-USDT")

    ordinary = await client.post(
        f"{API}/bot/cart/items",
        params={"telegram_id": 7405},
        headers=bot_h,
        json={
            "product_id": str(catalog.p5.id),
            "quantity": 1,
            "customer_input": {"phone_number": "0911000001"},
        },
    )
    assert ordinary.status_code == 201, ordinary.text

    usdt = await client.post(
        f"{API}/bot/cart/items",
        params={"telegram_id": 7405},
        headers=bot_h,
        json={
            "product_id": str(usdt_product.id),
            "quantity": 1,
            "usdt_amount": "1.25",
            "customer_input": {},
        },
    )
    assert usdt.status_code == 201, usdt.text

    response = await client.post(
        f"{API}/bot/cart/reward-preview",
        headers=bot_h,
        json={"telegram_id": 7405, "reward_code": code},
    )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["is_valid"] is True
    assert Decimal(result["subtotal_amount"]) == Decimal("193.00")
    assert Decimal(result["eligible_subtotal_amount"]) == Decimal("5.00")
    assert Decimal(result["discount_amount"]) == Decimal("2.50")
    assert Decimal(result["total_amount"]) == Decimal("190.50")
