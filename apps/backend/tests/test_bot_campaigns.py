import hashlib
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from app.models import Customer, Order, OrderStatus, PublicActivityOutbox
from app.models.referral import ReferralInvite
from app.models.rewards import (
    CampaignType,
    Referral,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
    RewardDelivery,
    RewardTransaction,
    RewardTransactionType,
    RewardType,
)
from sqlalchemy import select

from tests.helpers import API, register_customer


async def test_customer_registration_publishes_one_sanitized_event(
    client, bot_h, db
):
    registration = {
        "telegram_id": 987654321,
        "full_name": "Public Activity Test Customer",
        "telegram_username": "private_test_user",
        "phone": "+251900000000",
    }

    response = await client.put(
        f"{API}/bot/customers",
        headers=bot_h,
        json=registration,
    )
    assert response.status_code == 200, response.text

    events = (
        await db.scalars(
            select(PublicActivityOutbox).where(
                PublicActivityOutbox.event_type == "customer_registered"
            )
        )
    ).all()

    assert len(events) == 1
    assert events[0].payload["event_type"] == "customer_registered"
    assert set(events[0].payload) == {"event_type", "occurred_at"}

    update = {
        **registration,
        "full_name": "Updated Private Customer Name",
    }
    response = await client.put(
        f"{API}/bot/customers",
        headers=bot_h,
        json=update,
    )
    assert response.status_code == 200, response.text

    events_after_update = (
        await db.scalars(
            select(PublicActivityOutbox).where(
                PublicActivityOutbox.event_type == "customer_registered"
            )
        )
    ).all()

    assert len(events_after_update) == 1


async def _create_discount_campaign(db):
    now = datetime.now(UTC)
    campaign = RewardCampaign(
        name="Bot discount claim test",
        description="Test customer coupon claiming",
        campaign_type=CampaignType.DISCOUNT,
        reward_type="fixed_amount",
        reward_value=Decimal("5.00"),
        reward_cost=Decimal("5.00"),
        currency="ETB",
        minimum_paid_orders=0,
        referrals_required=3,
        max_claims=10,
        budget_limit=Decimal("100.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=7),
        is_active=True,
    )
    db.add(campaign)
    await db.commit()
    await db.refresh(campaign)
    return campaign



async def _create_referral_campaign(db):
    now = datetime.now(UTC)
    campaign = RewardCampaign(
        name="Bot referral restriction test",
        campaign_type=CampaignType.REFERRAL,
        reward_type=RewardType.STORE_CREDIT,
        reward_value=Decimal("1.00"),
        reward_cost=Decimal("1.00"),
        currency="ETB",
        referrals_required=1,
        minimum_qualifying_order_amount=Decimal("5.00"),
        max_winners=10,
        budget_limit=Decimal("100.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=7),
        is_active=True,
    )
    db.add(campaign)
    await db.commit()
    await db.refresh(campaign)
    return campaign


@pytest.mark.parametrize(
    "status",
    [RewardClaimStatus.FULFILLED, RewardClaimStatus.REDEEMED],
)
async def test_issued_referral_reward_blocks_new_invite(client, bot_h, db, status):
    await register_customer(client, bot_h)
    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 1001)
    )
    campaign = await _create_referral_campaign(db)
    db.add(
        RewardClaim(
            campaign_id=campaign.id,
            customer_id=customer.id,
            status=status,
            claimed_at=datetime.now(UTC),
        )
    )
    await db.commit()

    response = await client.post(
        f"{API}/bot/referrals/invites",
        headers=bot_h,
        json={"telegram_id": 1001, "campaign_id": str(campaign.id)},
    )

    assert response.status_code == 409
    assert "already received the reward" in response.json()["detail"]


async def test_old_invite_does_not_attribute_customer_after_reward_issued(
    client, bot_h, db
):
    await register_customer(client, bot_h)
    referrer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 1001)
    )
    campaign = await _create_referral_campaign(db)
    raw_token = "previously-generated-referral-token"

    db.add_all([
        RewardClaim(
            campaign_id=campaign.id,
            customer_id=referrer.id,
            status=RewardClaimStatus.FULFILLED,
            claimed_at=datetime.now(UTC),
        ),
        ReferralInvite(
            campaign_id=campaign.id,
            referrer_customer_id=referrer.id,
            code_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
            expires_at=campaign.ends_at,
            is_active=True,
        ),
    ])
    await db.commit()

    response = await client.put(
        f"{API}/bot/customers",
        headers=bot_h,
        json={
            "telegram_id": 1002,
            "full_name": "New Referred Customer",
            "referral_code": raw_token,
        },
    )

    assert response.status_code == 200, response.text
    referred = await db.scalar(
        select(Customer).where(Customer.telegram_id == 1002)
    )
    assert referred is not None
    referral = await db.scalar(
        select(Referral).where(
            Referral.campaign_id == campaign.id,
            Referral.referred_customer_id == referred.id,
        )
    )
    assert referral is None


async def test_rejected_referral_claim_does_not_block_new_invite(
    client, bot_h, db
):
    await register_customer(client, bot_h)
    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 1001)
    )
    campaign = await _create_referral_campaign(db)
    db.add(
        RewardClaim(
            campaign_id=campaign.id,
            customer_id=customer.id,
            status=RewardClaimStatus.REJECTED,
            claimed_at=datetime.now(UTC),
        )
    )
    await db.commit()

    response = await client.post(
        f"{API}/bot/referrals/invites",
        headers=bot_h,
        json={"telegram_id": 1001, "campaign_id": str(campaign.id)},
    )

    assert response.status_code == 200, response.text
    assert response.json()["start_parameter"]


async def test_customer_can_claim_discount_campaign_and_receive_one_time_code(
    client, bot_h, db
):
    await register_customer(client, bot_h)
    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 1001)
    )
    campaign = await _create_discount_campaign(db)

    response = await client.post(
        f"{API}/bot/campaigns/{campaign.id}/claim",
        headers=bot_h,
        json={"telegram_id": 1001},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["campaign_id"] == str(campaign.id)
    assert body["status"] == "reserved"
    assert body["code"]
    assert body["expires_at"] is not None

    claim = await db.get(RewardClaim, body["claim_id"])
    assert claim is not None
    assert claim.customer_id == customer.id
    assert claim.code_hash == hashlib.sha256(
        body["code"].encode("utf-8")
    ).hexdigest()
    assert claim.code_hash != body["code"]

    await db.refresh(campaign)
    assert campaign.reserved_budget == Decimal("5.00")
    assert campaign.spent_budget == Decimal("0.00")

    transactions = (
        await db.scalars(
            select(RewardTransaction).where(
                RewardTransaction.claim_id == claim.id,
                RewardTransaction.transaction_type == RewardTransactionType.RESERVE,
            )
        )
    ).all()
    assert len(transactions) == 1
    assert transactions[0].amount == Decimal("5.00")


async def test_customer_cannot_claim_same_discount_campaign_twice(
    client, bot_h, db
):
    await register_customer(client, bot_h)
    campaign = await _create_discount_campaign(db)
    url = f"{API}/bot/campaigns/{campaign.id}/claim"
    payload = {"telegram_id": 1001}

    first = await client.post(url, headers=bot_h, json=payload)
    assert first.status_code == 200, first.text

    second = await client.post(url, headers=bot_h, json=payload)
    assert second.status_code == 409
    assert second.json()["detail"] == "You have already claimed this campaign."

    claims = (
        await db.scalars(
            select(RewardClaim).where(
                RewardClaim.campaign_id == campaign.id
            )
        )
    ).all()
    assert len(claims) == 1

    await db.refresh(campaign)
    assert campaign.reserved_budget == Decimal("5.00")


@pytest.mark.parametrize("campaign_type", ["referral", "milestone", "personal_gift"])
async def test_customer_claim_endpoint_rejects_non_discount_campaign_types(
    client, bot_h, db, campaign_type
):
    await register_customer(client, bot_h)
    now = datetime.now(UTC)
    campaign = RewardCampaign(
        name="Non-discount campaign",
        campaign_type=CampaignType(campaign_type),
        reward_type="store_credit",
        reward_value=Decimal("5.00"),
        reward_cost=Decimal("5.00"),
        currency="ETB",
        minimum_paid_orders=0,
        referrals_required=3,
        max_winners=1 if campaign_type in {"referral", "milestone"} else None,
        budget_limit=Decimal("100.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=7),
        is_active=True,
    )
    db.add(campaign)
    await db.commit()
    await db.refresh(campaign)

    response = await client.post(
        f"{API}/bot/campaigns/{campaign.id}/claim",
        headers=bot_h,
        json={"telegram_id": 1001},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "This endpoint only supports discount campaigns."
    )


async def _create_milestone_campaign(db, *, active=True):
    now = datetime.now(UTC)
    campaign = RewardCampaign(
        name="Bot milestone progress test",
        description="Complete two orders to earn a reward",
        campaign_type=CampaignType.MILESTONE,
        reward_type="store_credit",
        reward_value=Decimal("25.00"),
        reward_cost=Decimal("10.00"),
        currency="ETB",
        minimum_paid_orders=2,
        max_winners=5,
        budget_limit=Decimal("50.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=2),
        ends_at=now + timedelta(days=2),
        is_active=active,
    )
    db.add(campaign)
    await db.flush()
    return campaign


async def _add_milestone_test_order(
    db, customer_id, *, status, currency="ETB", completed_at=None
):
    order = Order(
        order_number=f"MP{__import__('uuid').uuid4().hex[:12]}",
        customer_id=customer_id,
        status=status,
        completed_at=completed_at,
        subtotal_amount=Decimal("10.00"),
        discount_amount=Decimal("0.00"),
        total_amount=Decimal("10.00"),
        expires_at=datetime.now(UTC) + timedelta(days=1),
        currency=currency,
    )
    db.add(order)
    await db.flush()
    return order


async def test_customer_milestone_progress_counts_only_matching_completed_orders(
    client, bot_h, db
):
    await register_customer(client, bot_h)
    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 1001)
    )
    campaign = await _create_milestone_campaign(db)
    now = datetime.now(UTC)

    await _add_milestone_test_order(
        db, customer.id, status=OrderStatus.COMPLETED,
        completed_at=now - timedelta(hours=1),
    )
    await _add_milestone_test_order(
        db, customer.id, status=OrderStatus.PAID,
    )
    await _add_milestone_test_order(
        db, customer.id, status=OrderStatus.COMPLETED,
        currency="USD", completed_at=now - timedelta(minutes=30),
    )
    await _add_milestone_test_order(
        db, customer.id, status=OrderStatus.COMPLETED,
        completed_at=campaign.starts_at - timedelta(seconds=1),
    )
    await db.commit()

    response = await client.get(
        f"{API}/bot/milestones/progress",
        params={"telegram_id": 1001},
        headers=bot_h,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body) == 1
    assert body[0]["id"] == str(campaign.id)
    assert body[0]["minimum_completed_orders"] == 2
    assert body[0]["completed_orders"] == 1
    assert body[0]["claim_status"] is None


async def test_customer_can_see_awarded_milestone_after_campaign_exhaustion(
    client, bot_h, db
):
    await register_customer(client, bot_h)
    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 1001)
    )
    campaign = await _create_milestone_campaign(db, active=False)
    now = datetime.now(UTC)

    claim = RewardClaim(
        campaign_id=campaign.id,
        customer_id=customer.id,
        status=RewardClaimStatus.AWARDED,
        reserved_cost=Decimal("10.00"),
        actual_cost=Decimal("10.00"),
        claimed_at=now,
    )
    db.add(claim)
    await db.commit()

    response = await client.get(
        f"{API}/bot/milestones/progress",
        params={"telegram_id": 1001},
        headers=bot_h,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body) == 1
    assert body[0]["id"] == str(campaign.id)
    assert body[0]["claim_status"] == "awarded"
    assert body[0]["completed_orders"] == 0


@pytest.mark.parametrize(
    "claim_status",
    [
        RewardClaimStatus.REJECTED,
        RewardClaimStatus.CANCELLED,
        RewardClaimStatus.EXPIRED,
    ],
)
async def test_inactive_milestone_with_terminal_claim_is_hidden(
    client, bot_h, db, claim_status
):
    await register_customer(client, bot_h)
    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 1001)
    )
    campaign = await _create_milestone_campaign(db, active=False)

    db.add(
        RewardClaim(
            campaign_id=campaign.id,
            customer_id=customer.id,
            status=claim_status,
            reserved_cost=Decimal("10.00"),
            actual_cost=Decimal("0.00"),
            claimed_at=datetime.now(UTC),
        )
    )
    await db.commit()

    response = await client.get(
        f"{API}/bot/milestones/progress",
        params={"telegram_id": 1001},
        headers=bot_h,
    )

    assert response.status_code == 200, response.text
    assert response.json() == []


async def test_customer_milestone_progress_does_not_expose_other_customers_claims(
    client, bot_h, db
):
    await register_customer(client, bot_h, telegram_id=1001)
    await register_customer(client, bot_h, telegram_id=2002)
    other_customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 2002)
    )
    campaign = await _create_milestone_campaign(db, active=False)

    db.add(
        RewardClaim(
            campaign_id=campaign.id,
            customer_id=other_customer.id,
            status=RewardClaimStatus.AWARDED,
            reserved_cost=Decimal("10.00"),
            actual_cost=Decimal("10.00"),
            claimed_at=datetime.now(UTC),
        )
    )
    await db.commit()

    response = await client.get(
        f"{API}/bot/milestones/progress",
        params={"telegram_id": 1001},
        headers=bot_h,
    )

    assert response.status_code == 200, response.text
    assert response.json() == []



async def test_customer_my_rewards_filters_campaigns_and_claim_statuses(
    client, bot_h, db
):
    await register_customer(client, bot_h, telegram_id=1001)
    await register_customer(client, bot_h, telegram_id=2002)

    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 1001)
    )
    other = await db.scalar(
        select(Customer).where(Customer.telegram_id == 2002)
    )

    now = datetime.now(UTC)
    visible_types = (
        CampaignType.REFERRAL,
        CampaignType.MILESTONE,
        CampaignType.PERSONAL_GIFT,
    )
    hidden_types = (
        CampaignType.DISCOUNT,
        CampaignType.LUCKY_DRAW,
    )

    for index, campaign_type in enumerate((*visible_types, *hidden_types)):
        campaign = RewardCampaign(
            name=f"My Rewards filter {index}",
            campaign_type=campaign_type,
            reward_type=RewardType.STORE_CREDIT,
            reward_value=Decimal("10.00"),
            reward_cost=Decimal("10.00"),
            currency="ETB",
            minimum_paid_orders=0,
            referrals_required=1,
            max_winners=5,
            budget_limit=Decimal("100.00"),
            reserved_budget=Decimal("0.00"),
            spent_budget=Decimal("0.00"),
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=7),
            is_active=False,
        )
        db.add(campaign)
        await db.flush()

        db.add(
            RewardClaim(
                campaign_id=campaign.id,
                customer_id=customer.id,
                status=RewardClaimStatus.AWARDED,
                reserved_cost=Decimal("10.00"),
                actual_cost=Decimal("10.00"),
                claimed_at=now,
            )
        )

    rejected_campaign = RewardCampaign(
        name="Rejected reward",
        campaign_type=CampaignType.PERSONAL_GIFT,
        reward_type=RewardType.STORE_CREDIT,
        reward_value=Decimal("10.00"),
        reward_cost=Decimal("10.00"),
        currency="ETB",
        budget_limit=Decimal("100.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=7),
        is_active=False,
    )
    db.add(rejected_campaign)
    await db.flush()

    db.add(
        RewardClaim(
            campaign_id=rejected_campaign.id,
            customer_id=customer.id,
            status=RewardClaimStatus.REJECTED,
            reserved_cost=Decimal("0.00"),
            actual_cost=Decimal("0.00"),
            claimed_at=now,
        )
    )

    other_campaign = RewardCampaign(
        name="Another customer's reward",
        campaign_type=CampaignType.PERSONAL_GIFT,
        reward_type=RewardType.STORE_CREDIT,
        reward_value=Decimal("10.00"),
        reward_cost=Decimal("10.00"),
        currency="ETB",
        budget_limit=Decimal("100.00"),
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=7),
        is_active=False,
    )
    db.add(other_campaign)
    await db.flush()

    db.add(
        RewardClaim(
            campaign_id=other_campaign.id,
            customer_id=other.id,
            status=RewardClaimStatus.AWARDED,
            reserved_cost=Decimal("10.00"),
            actual_cost=Decimal("10.00"),
            claimed_at=now,
        )
    )
    await db.commit()

    response = await client.get(
        f"{API}/bot/my-rewards",
        params={"telegram_id": 1001},
        headers=bot_h,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body) == 3
    assert {item["campaign_type"] for item in body} == {
        "referral", "milestone", "personal_gift"
    }
    assert all(item["claim_status"] == "awarded" for item in body)
    assert all(item["campaign_name"] != "Another customer's reward" for item in body)


async def test_customer_my_rewards_hides_delivery_details_until_delivered(
    client, bot_h, db, catalog
):
    await register_customer(client, bot_h, telegram_id=1001)
    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == 1001)
    )

    now = datetime.now(UTC)
    results = []

    for status, claim_status in (
        ("pending", RewardClaimStatus.AWARDED),
        ("delivered", RewardClaimStatus.FULFILLED),
    ):
        campaign = RewardCampaign(
            name=f"Delivery privacy {status}",
            campaign_type=CampaignType.PERSONAL_GIFT,
            reward_type=RewardType.FREE_ADDON,
            reward_value=Decimal("0.00"),
            reward_cost=Decimal("10.00"),
            currency="ETB",
            reward_product_id=catalog.p5.id,
            reward_quantity=1,
            budget_limit=Decimal("100.00"),
            reserved_budget=Decimal("10.00"),
            spent_budget=Decimal("0.00"),
            starts_at=now - timedelta(days=1),
            ends_at=now + timedelta(days=7),
            is_active=False,
        )
        db.add(campaign)
        await db.flush()

        claim = RewardClaim(
            campaign_id=campaign.id,
            customer_id=customer.id,
            status=claim_status,
            reserved_cost=Decimal("10.00"),
            actual_cost=Decimal("10.00"),
            claimed_at=now,
        )
        db.add(claim)
        await db.flush()

        delivery = RewardDelivery(
            claim_id=claim.id,
            product_id=catalog.p5.id,
            product_name_snapshot=catalog.p5.name,
            product_details_snapshot=catalog.p5.details or {},
            product_input_fields_snapshot=catalog.p5.input_fields or [],
            quantity=1,
            customer_snapshot={"telegram_id": 1001},
            status=status,
            delivery_reference="PRIVATE-REFERENCE",
            delivery_notes="PRIVATE-NOTES",
            delivery_details={"account": "private-account"},
        )
        db.add(delivery)
        results.append(status)

    await db.commit()

    response = await client.get(
        f"{API}/bot/my-rewards",
        params={"telegram_id": 1001},
        headers=bot_h,
    )

    assert response.status_code == 200, response.text
    body = {item["delivery_status"]: item for item in response.json()}

    pending = body["pending"]
    assert pending["delivery_reference"] is None
    assert pending["delivery_notes"] is None
    assert pending["delivery_details"] == {}

    delivered = body["delivered"]
    assert delivered["delivery_reference"] == "PRIVATE-REFERENCE"
    assert delivered["delivery_notes"] == "PRIVATE-NOTES"
    assert delivered["delivery_details"] == {
        "account": "private-account"
    }
