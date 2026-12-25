from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest_asyncio
from app.models import Customer, Order, OrderAssignment
from app.models.public_activity import PublicActivityOutbox
from app.models.rewards import (
    CampaignType,
    Referral,
    ReferralStatus,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
)
from app.models.wallet import WalletAccount, WalletTransaction
from sqlalchemy import select

from tests.helpers import API, claim, get_order, ingest, place_order, register_customer


@pytest_asyncio.fixture(autouse=True)
async def _customer(client, bot_h):
    await register_customer(client, bot_h)


async def _paid_order(client, bot_h, device_h, catalog, reference):
    order = await place_order(client, bot_h, catalog.p5.id)
    await claim(client, bot_h, order["order_number"], reference)
    await ingest(client, device_h, reference, "5.00")
    assert (await get_order(client, bot_h, order["order_number"]))["status"] == "paid"
    return order["order_number"]


def _admin_params(admin_id=9001):
    return {"admin_telegram_id": admin_id}


async def test_admin_detail_carries_what_is_needed_to_deliver(
    client, bot_h, device_h, catalog
):
    number = await _paid_order(client, bot_h, device_h, catalog, "ADMIN00001")
    r = await client.get(
        f"{API}/bot/admin/orders/{number}",
        headers=bot_h,
        params=_admin_params(),
    )
    assert r.status_code == 200
    detail = r.json()
    assert detail["status"] == "paid"
    assert detail["items"][0]["customer_input"] == {"phone_number": "0911000000"}
    assert detail["customer"]["telegram_id"] == 1001
    [payment] = detail["payments"]
    assert payment["status"] == "verified"
    assert payment["verification_method"] == "auto"


async def test_todo_lists_only_assigned_paid_and_processing_orders(
    client, bot_h, device_h, catalog
):
    paid = await _paid_order(client, bot_h, device_h, catalog, "ADMIN00002")
    await place_order(client, bot_h, catalog.p5.id)

    r = await client.get(
        f"{API}/bot/admin/todo",
        headers=bot_h,
        params=_admin_params(),
    )
    assert r.status_code == 200
    assert [o["order_number"] for o in r.json()] == [paid]


async def test_admin_can_move_assigned_order_to_processing_then_completed(
    client, bot_h, device_h, catalog, db
):
    number = await _paid_order(client, bot_h, device_h, catalog, "ADMIN00003")
    url = f"{API}/bot/admin/orders/{number}/status"

    r = await client.post(
        url,
        json={"status": "processing"},
        headers=bot_h,
        params=_admin_params(),
    )
    assert r.status_code == 200 and r.json()["status"] == "processing"

    order = await db.scalar(select(Order).where(Order.order_number == number))
    announcements = list(
        await db.scalars(
            select(PublicActivityOutbox).where(
                PublicActivityOutbox.event_type == "order_confirmed"
            )
        )
    )
    assert len(announcements) == 1
    assert announcements[0].event_key == f"order_confirmed:{order.id}"
    assert announcements[0].payload["order_number"] == (
        number[:3] + "***" + number[-2:]
    )
    assert announcements[0].payload["product_names"] == ["5 Birr Daily"]
    assert announcements[0].payload["amount"] == "5.00"
    assert announcements[0].payload["currency"] == "ETB"

    r = await client.post(
        url,
        json={"status": "completed"},
        headers=bot_h,
        params=_admin_params(),
    )
    assert r.status_code == 200 and r.json()["status"] == "completed"

    retry = await client.post(
        url,
        json={"status": "completed"},
        headers=bot_h,
        params=_admin_params(),
    )
    assert retry.status_code == 409
    assert len(
        list(
            await db.scalars(
                select(PublicActivityOutbox).where(
                    PublicActivityOutbox.event_type == "order_confirmed"
                )
            )
        )
    ) == 1
    assert retry.json()["detail"] == (
        "Cannot move an order from completed to completed"
    )
    assert (await get_order(client, bot_h, number))["status"] == "completed"

    order = await db.scalar(select(Order).where(Order.order_number == number))
    await db.refresh(order)
    assert order.completed_at is not None
    completed_at = order.completed_at
    order.notes = "Edited after completion"
    await db.commit()
    await db.refresh(order)
    assert order.completed_at == completed_at

    assignment = await db.scalar(
        select(OrderAssignment).where(OrderAssignment.order_id == order.id)
    )
    assert assignment.assigned_admin_telegram_id == 9001
    assert assignment.fulfilled_by_telegram_id == 9001
    assert assignment.fulfilled_at is not None

    todo = await client.get(
        f"{API}/bot/admin/todo",
        headers=bot_h,
        params=_admin_params(),
    )
    assert todo.status_code == 200
    assert todo.json() == []


async def test_admin_cannot_access_another_admins_order(
    client, bot_h, device_h, catalog
):
    first = await _paid_order(client, bot_h, device_h, catalog, "OWNER000001")
    second = await _paid_order(client, bot_h, device_h, catalog, "OWNER000002")

    # The first and second paid orders are assigned to 9001 and 9002.
    first_detail = await client.get(
        f"{API}/bot/admin/orders/{first}",
        headers=bot_h,
        params=_admin_params(9001),
    )
    second_detail = await client.get(
        f"{API}/bot/admin/orders/{second}",
        headers=bot_h,
        params=_admin_params(9001),
    )
    assert first_detail.status_code == 200
    assert second_detail.status_code == 404

    # Admin 9002 can access the second order, but not the first.
    second_detail = await client.get(
        f"{API}/bot/admin/orders/{second}",
        headers=bot_h,
        params=_admin_params(9002),
    )
    first_detail = await client.get(
        f"{API}/bot/admin/orders/{first}",
        headers=bot_h,
        params=_admin_params(9002),
    )
    assert second_detail.status_code == 200
    assert first_detail.status_code == 404


async def test_admin_cannot_update_another_admins_order(
    client, bot_h, device_h, catalog
):
    number = await _paid_order(client, bot_h, device_h, catalog, "OWNER000003")

    # This order belongs to 9001. Admin 9002 must not change it.
    r = await client.post(
        f"{API}/bot/admin/orders/{number}/status",
        json={"status": "processing"},
        headers=bot_h,
        params=_admin_params(9002),
    )
    assert r.status_code == 404
    assert (await get_order(client, bot_h, number))["status"] == "paid"


async def test_unconfigured_telegram_id_is_forbidden(client, bot_h):
    r = await client.get(
        f"{API}/bot/admin/todo",
        headers=bot_h,
        params=_admin_params(777777),
    )
    assert r.status_code == 403


async def test_admin_identity_is_required(client, bot_h):
    assert (await client.get(
        f"{API}/bot/admin/todo", headers=bot_h
    )).status_code == 422

    assert (await client.get(
        f"{API}/bot/admin/orders/BC-X", headers=bot_h
    )).status_code == 422

    assert (await client.post(
        f"{API}/bot/admin/orders/BC-X/status",
        json={"status": "processing"},
        headers=bot_h,
    )).status_code == 422


async def test_invalid_admin_moves_are_refused(
    client, bot_h, catalog, device_h
):
    unpaid = await place_order(client, bot_h, catalog.p5.id)
    url = f"{API}/bot/admin/orders/{unpaid['order_number']}/status"

    r = await client.post(
        url,
        json={"status": "processing"},
        headers=bot_h,
        params=_admin_params(),
    )
    # Unpaid orders have no assignment, so they are hidden from admin endpoints.
    assert r.status_code == 404

    paid = await _paid_order(client, bot_h, device_h, catalog, "ADMIN00004")
    url = f"{API}/bot/admin/orders/{paid}/status"

    for status in ("refunded", "paid"):
        r = await client.post(
            url,
            json={"status": status},
            headers=bot_h,
            params=_admin_params(),
        )
        assert r.status_code == 422

    r = await client.post(
        f"{API}/bot/admin/orders/BC-NOPE0000/status",
        json={"status": "processing"},
        headers=bot_h,
        params=_admin_params(),
    )
    assert r.status_code == 404


async def test_admin_endpoints_still_require_the_bot_key(client):
    assert (await client.get(
        f"{API}/bot/admin/todo",
        params=_admin_params(),
    )).status_code == 401

    assert (await client.get(
        f"{API}/bot/admin/orders/BC-X",
        params=_admin_params(),
    )).status_code == 401

    assert (await client.post(
        f"{API}/bot/admin/orders/BC-X/status",
        json={"status": "processing"},
        params=_admin_params(),
    )).status_code == 401


async def test_telegram_admin_completion_triggers_milestone_reward(
    client, bot_h, device_h, catalog, db
):
    first = await _paid_order(client, bot_h, device_h, catalog, "MILESTONEBOT001")
    second = await _paid_order(client, bot_h, device_h, catalog, "MILESTONEBOT002")

    now = datetime.now(UTC)

    referred_customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 1001)
    )
    assert referred_customer is not None

    referrer = Customer(full_name="Bot admin referral test referrer")
    db.add(referrer)
    await db.flush()

    referral_campaign = RewardCampaign(
        name="Telegram admin route referral test",
        campaign_type=CampaignType.REFERRAL,
        reward_type="STORE_CREDIT",
        reward_value=Decimal("10.00"),
        reward_cost=Decimal("5.00"),
        currency="ETB",
        referrals_required=1,
        minimum_qualifying_order_amount=Decimal("5.00"),
        max_winners=1,
        budget_limit=Decimal("5.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=1),
        is_active=True,
    )
    referral_campaign.eligible_products = [catalog.p5]
    db.add(referral_campaign)
    await db.flush()

    referral = Referral(
        campaign_id=referral_campaign.id,
        referrer_customer_id=referrer.id,
        referred_customer_id=referred_customer.id,
        status=ReferralStatus.PENDING,
    )
    db.add(referral)

    campaign = RewardCampaign(
        name="Telegram admin route milestone test",
        campaign_type=CampaignType.MILESTONE,
        reward_type="STORE_CREDIT",
        reward_value=Decimal("25.00"),
        reward_cost=Decimal("10.00"),
        currency="ETB",
        minimum_paid_orders=2,
        max_winners=1,
        budget_limit=Decimal("10.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=1),
        is_active=True,
    )
    db.add(campaign)
    await db.commit()

    # Complete the first order through the established admin route.
    first_assignment = await db.scalar(
        select(OrderAssignment).join(Order).where(Order.order_number == first)
    )
    first_admin_id = first_assignment.assigned_admin_telegram_id
    first_url = f"{API}/bot/admin/orders/{first}/status"
    for status in ("processing", "completed"):
        response = await client.post(
            first_url,
            json={"status": status},
            headers=bot_h,
            params=_admin_params(first_admin_id),
        )
        assert response.status_code == 200, response.text

    # Complete the second order using the admin to whom it was assigned.
    second_assignment = await db.scalar(
        select(OrderAssignment).join(Order).where(Order.order_number == second)
    )
    second_admin_id = second_assignment.assigned_admin_telegram_id
    second_url = f"{API}/bot/admin/orders/{second}/status"
    for status in ("processing", "completed"):
        response = await client.post(
            second_url,
            json={"status": status},
            headers=bot_h,
            params=_admin_params(second_admin_id),
        )
        assert response.status_code == 200, response.text

    claims = list(
        (
            await db.scalars(
                select(RewardClaim).where(RewardClaim.campaign_id == campaign.id)
            )
        ).all()
    )
    assert len(claims) == 1
    assert claims[0].status == RewardClaimStatus.FULFILLED

    wallet = await db.scalar(
        select(WalletAccount).where(
            WalletAccount.customer_id == claims[0].customer_id,
            WalletAccount.currency == "ETB",
        )
    )
    assert wallet is not None
    assert wallet.balance == Decimal("25.00")

    transactions = list(
        (
            await db.scalars(
                select(WalletTransaction).where(
                    WalletTransaction.source_id == claims[0].id
                )
            )
        ).all()
    )
    assert len(transactions) == 1

    await db.refresh(referral)
    assert referral.status == ReferralStatus.REWARDED

    first_order = await db.scalar(
        select(Order).where(Order.order_number == first)
    )
    assert first_order is not None
    assert referral.qualifying_order_id == first_order.id

    referral_claim = await db.scalar(
        select(RewardClaim).where(
            RewardClaim.campaign_id == referral_campaign.id,
            RewardClaim.customer_id == referrer.id,
        )
    )
    assert referral_claim is not None
    assert referral_claim.status == RewardClaimStatus.FULFILLED

    referrer_wallet = await db.scalar(
        select(WalletAccount).where(
            WalletAccount.customer_id == referrer.id,
            WalletAccount.currency == "ETB",
        )
    )
    assert referrer_wallet is not None
    assert referrer_wallet.balance == Decimal("10.00")

    referral_transactions = list(
        (
            await db.scalars(
                select(WalletTransaction).where(
                    WalletTransaction.source_id == referral_claim.id
                )
            )
        ).all()
    )
    assert len(referral_transactions) == 1
