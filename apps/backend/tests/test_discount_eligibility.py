import hashlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import Customer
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
