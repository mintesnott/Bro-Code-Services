import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

import app.services.personal_gifts as personal_gift_service
from app.models import Customer
from app.models.reward_notification import RewardCustomerNotificationOutbox
from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
    RewardDelivery,
    RewardDeliveryOutbox,
    RewardTransaction,
)
from app.models.wallet import WalletAccount, WalletTransaction
from tests.helpers import API


async def _create_personal_gift(db, customer=None, *, reward_type="store_credit",
                                catalog=None, budget=Decimal("100.00"),
                                reward_cost=Decimal("10.00"), max_claims=5):
    now = datetime.now(UTC)
    customer = customer or Customer(full_name="Personal Gift Customer")
    campaign = RewardCampaign(
        name=f"Personal Gift {uuid.uuid4().hex[:8]}",
        campaign_type=CampaignType.PERSONAL_GIFT,
        reward_type=reward_type,
        reward_value=Decimal("20.00") if reward_type == "store_credit" else Decimal("0.00"),
        reward_cost=reward_cost,
        currency="ETB",
        reward_product_id=catalog.p5.id if catalog else None,
        reward_quantity=1,
        max_claims=max_claims,
        budget_limit=budget,
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=7),
        is_active=True,
    )
    db.add_all([customer, campaign])
    await db.commit()
    return customer, campaign


async def _assign(client, headers, campaign_id, customer_id):
    return await client.post(
        f"{API}/admin/reward-claims/personal-gifts/{campaign_id}/assign",
        headers=headers,
        json={"customer_id": str(customer_id)},
    )


@pytest.mark.asyncio
async def test_admin_assigns_store_credit_personal_gift(
    client, db, admin_h
):
    customer, campaign = await _create_personal_gift(db)

    response = await _assign(client, admin_h, campaign.id, customer.id)

    assert response.status_code == 200
    claim_id = response.json()["id"]
    assert response.json()["status"] == RewardClaimStatus.FULFILLED.value

    wallet = await db.scalar(
        select(WalletAccount).where(
            WalletAccount.customer_id == customer.id,
            WalletAccount.currency == "ETB",
        )
    )
    wallet_transactions = list(
        (
            await db.scalars(
                select(WalletTransaction).where(
                    WalletTransaction.source_id == uuid.UUID(claim_id)
                )
            )
        ).all()
    )
    ledger = list(
        (
            await db.scalars(
                select(RewardTransaction).where(
                    RewardTransaction.claim_id == uuid.UUID(claim_id)
                )
            )
        ).all()
    )

    await db.refresh(campaign)
    assert wallet is not None
    assert wallet.balance == Decimal("20.00")
    assert len(wallet_transactions) == 1
    assert len(ledger) == 2
    assert campaign.reserved_budget == Decimal("0.00")
    assert campaign.spent_budget == Decimal("10.00")


@pytest.mark.asyncio
async def test_personal_gift_assignment_queues_customer_notification(
    client, db, admin_h
):
    customer = Customer(
        full_name="Gift Notification Customer",
        telegram_id=987654321,
    )
    customer, campaign = await _create_personal_gift(db, customer=customer)

    response = await _assign(client, admin_h, campaign.id, customer.id)

    assert response.status_code == 200, response.text
    claim_id = uuid.UUID(response.json()["id"])
    notification = await db.scalar(
        select(RewardCustomerNotificationOutbox).where(
            RewardCustomerNotificationOutbox.claim_id == claim_id,
            RewardCustomerNotificationOutbox.event_type == "personal_gift_assigned",
        )
    )
    assert notification is not None
    assert notification.recipient_telegram_id == customer.telegram_id
    assert notification.status == "pending"
    assert notification.payload == {
        "campaign_name": campaign.name,
        "reward_type": "store_credit",
        "reward_value": "20.00",
        "currency": "ETB",
        "product_name": None,
    }


@pytest.mark.asyncio
async def test_personal_gift_without_telegram_id_does_not_queue_notification(
    client, db, admin_h
):
    customer, campaign = await _create_personal_gift(db)

    response = await _assign(client, admin_h, campaign.id, customer.id)

    assert response.status_code == 200, response.text
    claim_id = uuid.UUID(response.json()["id"])
    notification = await db.scalar(
        select(RewardCustomerNotificationOutbox).where(
            RewardCustomerNotificationOutbox.claim_id == claim_id
        )
    )
    assert notification is None


@pytest.mark.asyncio
async def test_admin_assigns_free_addon_and_creates_delivery_task(
    client, db, admin_h, catalog
):
    customer, campaign = await _create_personal_gift(
        db, reward_type="free_addon", catalog=catalog
    )

    response = await _assign(client, admin_h, campaign.id, customer.id)

    assert response.status_code == 200
    claim_id = uuid.UUID(response.json()["id"])
    assert response.json()["status"] == RewardClaimStatus.AWARDED.value

    delivery = await db.scalar(
        select(RewardDelivery).where(RewardDelivery.claim_id == claim_id)
    )
    outbox = await db.scalar(
        select(RewardDeliveryOutbox).where(
            RewardDeliveryOutbox.claim_id == claim_id
        )
    )
    assert delivery is not None
    assert delivery.product_id == catalog.p5.id
    assert delivery.product_name_snapshot == catalog.p5.name
    assert delivery.product_input_fields_snapshot == catalog.p5.input_fields
    assert delivery.status == "pending"
    assert outbox is not None
    assert outbox.status == "pending"


@pytest.mark.asyncio
async def test_personal_gift_delivery_failure_rolls_back_assignment(
    client, db, admin_h, catalog, monkeypatch
):
    customer, campaign = await _create_personal_gift(
        db, reward_type="free_addon", catalog=catalog
    )

    async def fail_delivery(*args, **kwargs):
        raise HTTPException(500, "Simulated delivery creation failure")

    monkeypatch.setattr(
        personal_gift_service,
        "create_reward_delivery",
        fail_delivery,
    )

    response = await _assign(client, admin_h, campaign.id, customer.id)

    assert response.status_code == 500

    claim_count = await db.scalar(
        select(func.count(RewardClaim.id)).where(
            RewardClaim.campaign_id == campaign.id
        )
    )
    reward_transaction_count = await db.scalar(
        select(func.count(RewardTransaction.id)).where(
            RewardTransaction.campaign_id == campaign.id
        )
    )
    delivery_count = await db.scalar(
        select(func.count(RewardDelivery.id))
    )
    outbox_count = await db.scalar(
        select(func.count(RewardDeliveryOutbox.id))
    )

    await db.refresh(campaign)

    assert claim_count == 0
    assert reward_transaction_count == 0
    assert delivery_count == 0
    assert outbox_count == 0
    assert campaign.reserved_budget == Decimal("0.00")
    assert campaign.spent_budget == Decimal("0.00")


@pytest.mark.asyncio
async def test_admin_rejects_legacy_physical_gift_assignment_without_side_effects(
    client, db, admin_h, catalog
):
    customer, campaign = await _create_personal_gift(
        db, reward_type="physical_gift", catalog=catalog
    )

    response = await _assign(client, admin_h, campaign.id, customer.id)

    assert response.status_code == 409, response.text
    assert response.json()["detail"] == "Unsupported personal-gift reward type."

    claim_count = await db.scalar(
        select(func.count(RewardClaim.id)).where(
            RewardClaim.campaign_id == campaign.id
        )
    )
    transaction_count = await db.scalar(
        select(func.count(RewardTransaction.id)).where(
            RewardTransaction.campaign_id == campaign.id
        )
    )
    delivery_count = await db.scalar(
        select(func.count(RewardDelivery.id))
    )
    outbox_count = await db.scalar(
        select(func.count(RewardDeliveryOutbox.id))
    )

    await db.refresh(campaign)

    assert claim_count == 0
    assert transaction_count == 0
    assert delivery_count == 0
    assert outbox_count == 0
    assert campaign.reserved_budget == Decimal("0.00")
    assert campaign.spent_budget == Decimal("0.00")


@pytest.mark.asyncio
async def test_delivery_confirmation_rejects_duplicate_normalized_detail_keys(
    client, db, admin_h, catalog
):
    _, _, claim_id = await _create_free_addon_delivery(
        client, db, admin_h, catalog
    )
    required_field = next(
        field for field in catalog.p5.input_fields if field.get("required", True)
    )
    key = required_field["key"]

    response = await client.post(
        f"{API}/admin/reward-claims/{claim_id}/confirm-delivery",
        headers=admin_h,
        json={
            "delivery_reference": "DELIVERY-DUPLICATE-KEY",
            "delivery_details": {
                key: "first-value",
                f" {key} ": "second-value",
            },
        },
    )

    assert response.status_code == 422

    delivery = await db.scalar(
        select(RewardDelivery).where(RewardDelivery.claim_id == claim_id)
    )
    assert delivery.status == "pending"
    assert delivery.delivery_details == {}


@pytest.mark.asyncio
async def test_duplicate_personal_gift_assignment_returns_conflict(
    client, db, admin_h
):
    customer, campaign = await _create_personal_gift(db)

    first = await _assign(client, admin_h, campaign.id, customer.id)
    second = await _assign(client, admin_h, campaign.id, customer.id)

    assert first.status_code == 200
    assert second.status_code == 409

    claims = list(
        (
            await db.scalars(
                select(RewardClaim).where(
                    RewardClaim.campaign_id == campaign.id,
                    RewardClaim.customer_id == customer.id,
                )
            )
        ).all()
    )
    assert len(claims) == 1


@pytest.mark.asyncio
async def test_personal_gift_assignment_rejects_insufficient_budget(
    client, db, admin_h
):
    customer, campaign = await _create_personal_gift(
        db, budget=Decimal("5.00")
    )

    response = await _assign(client, admin_h, campaign.id, customer.id)

    assert response.status_code == 409
    assert await db.scalar(
        select(RewardClaim.id).where(RewardClaim.campaign_id == campaign.id)
    ) is None


@pytest.mark.asyncio
async def test_personal_gift_assignment_rejects_blocked_customer(
    client, db, admin_h
):
    customer = Customer(full_name="Blocked Gift Customer", is_blocked=True)
    customer, campaign = await _create_personal_gift(db, customer)

    response = await _assign(client, admin_h, campaign.id, customer.id)

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_personal_gift_assignment_enforces_max_claims(
    client, db, admin_h
):
    first_customer, campaign = await _create_personal_gift(
        db, max_claims=1
    )
    second_customer = Customer(full_name="Second Gift Customer")
    db.add(second_customer)
    await db.commit()

    first = await _assign(client, admin_h, campaign.id, first_customer.id)
    second = await _assign(client, admin_h, campaign.id, second_customer.id)

    assert first.status_code == 200
    assert second.status_code == 409


@pytest.mark.asyncio
async def test_support_cannot_assign_personal_gifts(
    client, db, support_h
):
    customer, campaign = await _create_personal_gift(db)

    response = await _assign(client, support_h, campaign.id, customer.id)

    assert response.status_code == 403


async def _create_free_addon_delivery(
    client, db, admin_h, catalog, customer=None
):
    customer, campaign = await _create_personal_gift(
        db, customer=customer, reward_type="free_addon", catalog=catalog
    )
    response = await _assign(client, admin_h, campaign.id, customer.id)
    assert response.status_code == 200, response.text
    return customer, campaign, uuid.UUID(response.json()["id"])


@pytest.mark.asyncio
async def test_delivery_confirmation_requires_required_product_details(
    client, db, admin_h, catalog
):
    _, _, claim_id = await _create_free_addon_delivery(
        client, db, admin_h, catalog
    )

    response = await client.post(
        f"{API}/admin/reward-claims/{claim_id}/confirm-delivery",
        headers=admin_h,
        json={"delivery_reference": "DELIVERY-001"},
    )

    assert response.status_code == 422
    delivery = await db.scalar(
        select(RewardDelivery).where(RewardDelivery.claim_id == claim_id)
    )
    claim = await db.get(RewardClaim, claim_id)
    assert delivery.status == "pending"
    assert delivery.delivery_details == {}
    assert claim.status == RewardClaimStatus.AWARDED


@pytest.mark.asyncio
async def test_delivery_confirmation_rejects_unknown_product_detail_fields(
    client, db, admin_h, catalog
):
    _, _, claim_id = await _create_free_addon_delivery(
        client, db, admin_h, catalog
    )

    response = await client.post(
        f"{API}/admin/reward-claims/{claim_id}/confirm-delivery",
        headers=admin_h,
        json={
            "delivery_reference": "DELIVERY-002",
            "delivery_details": {"unknown_field": "unexpected"},
        },
    )

    assert response.status_code == 422
    delivery = await db.scalar(
        select(RewardDelivery).where(RewardDelivery.claim_id == claim_id)
    )
    assert delivery.status == "pending"
    assert delivery.delivery_details == {}


@pytest.mark.asyncio
async def test_admin_confirms_delivery_and_persists_product_details(
    client, db, admin_h, catalog
):
    _, _, claim_id = await _create_free_addon_delivery(
        client, db, admin_h, catalog
    )
    required_field = next(
        field for field in catalog.p5.input_fields if field.get("required", True)
    )
    key = required_field["key"]
    value = "+251911123456"

    response = await client.post(
        f"{API}/admin/reward-claims/{claim_id}/confirm-delivery",
        headers=admin_h,
        json={
            "delivery_reference": "DELIVERY-003",
            "delivery_details": {key: value},
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == RewardClaimStatus.FULFILLED.value

    delivery = await db.scalar(
        select(RewardDelivery).where(RewardDelivery.claim_id == claim_id)
    )
    assert delivery.status == "delivered"
    assert delivery.delivery_reference == "DELIVERY-003"
    assert delivery.delivery_details == {key: value}

    detail_response = await client.get(
        f"{API}/admin/reward-claims/deliveries/{claim_id}",
        headers=admin_h,
    )
    assert detail_response.status_code == 200, detail_response.text
    assert detail_response.json()["delivery_details"] == {key: value}


@pytest.mark.asyncio
async def test_delivery_completion_queues_one_customer_notification(
    client, db, admin_h, catalog
):
    customer = Customer(
        full_name="Delivery Notification Customer",
        telegram_id=987654322,
    )
    _, _, claim_id = await _create_free_addon_delivery(
        client, db, admin_h, catalog, customer=customer
    )
    required_field = next(
        field for field in catalog.p5.input_fields if field.get("required", True)
    )
    key = required_field["key"]

    payload = {
        "delivery_reference": "PRIVATE-REFERENCE",
        "delivery_notes": "Private delivery notes",
        "delivery_details": {key: "private-customer-detail"},
    }
    response = await client.post(
        f"{API}/admin/reward-claims/{claim_id}/confirm-delivery",
        headers=admin_h,
        json=payload,
    )
    assert response.status_code == 200, response.text

    notification = await db.scalar(
        select(RewardCustomerNotificationOutbox).where(
            RewardCustomerNotificationOutbox.claim_id == claim_id,
            RewardCustomerNotificationOutbox.event_type
            == "reward_delivery_completed",
        )
    )
    assert notification is not None
    assert notification.recipient_telegram_id == customer.telegram_id
    assert notification.status == "pending"
    assert notification.payload == {
        "campaign_name": notification.payload["campaign_name"],
        "reward_type": "free_addon",
        "product_name": catalog.p5.name,
    }
    assert "PRIVATE-REFERENCE" not in str(notification.payload)
    assert "Private delivery notes" not in str(notification.payload)
    assert "private-customer-detail" not in str(notification.payload)

    # Reconfirming an already completed delivery must not enqueue another event.
    repeated = await client.post(
        f"{API}/admin/reward-claims/{claim_id}/confirm-delivery",
        headers=admin_h,
        json=payload,
    )
    assert repeated.status_code == 200, repeated.text

    notifications = list(
        (
            await db.scalars(
                select(RewardCustomerNotificationOutbox).where(
                    RewardCustomerNotificationOutbox.claim_id == claim_id,
                    RewardCustomerNotificationOutbox.event_type
                    == "reward_delivery_completed",
                )
            )
        ).all()
    )
    assert len(notifications) == 1


@pytest.mark.asyncio
async def test_repeated_api_delivery_confirmation_does_not_overwrite_details(
    client, db, admin_h, catalog
):
    _, _, claim_id = await _create_free_addon_delivery(
        client, db, admin_h, catalog
    )
    required_field = next(
        field for field in catalog.p5.input_fields if field.get("required", True)
    )
    key = required_field["key"]

    first = await client.post(
        f"{API}/admin/reward-claims/{claim_id}/confirm-delivery",
        headers=admin_h,
        json={
            "delivery_reference": "DELIVERY-FIRST",
            "delivery_details": {key: "first-value"},
        },
    )
    assert first.status_code == 200, first.text

    repeated = await client.post(
        f"{API}/admin/reward-claims/{claim_id}/confirm-delivery",
        headers=admin_h,
        json={
            "delivery_reference": "DELIVERY-SECOND",
            "delivery_details": {key: "second-value"},
        },
    )
    assert repeated.status_code == 200, repeated.text

    delivery = await db.scalar(
        select(RewardDelivery).where(RewardDelivery.claim_id == claim_id)
    )
    assert delivery.status == "delivered"
    assert delivery.delivery_reference == "DELIVERY-FIRST"
    assert delivery.delivery_details == {key: "first-value"}


@pytest.mark.asyncio
async def test_support_cannot_access_or_confirm_reward_deliveries(
    client, db, admin_h, support_h, catalog
):
    _, _, claim_id = await _create_free_addon_delivery(
        client, db, admin_h, catalog
    )

    listing = await client.get(
        f"{API}/admin/reward-claims/deliveries",
        headers=support_h,
    )
    detail = await client.get(
        f"{API}/admin/reward-claims/deliveries/{claim_id}",
        headers=support_h,
    )
    confirmation = await client.post(
        f"{API}/admin/reward-claims/{claim_id}/confirm-delivery",
        headers=support_h,
        json={"delivery_reference": "NOT-AUTHORIZED"},
    )

    assert listing.status_code == 403
    assert detail.status_code == 403
    assert confirmation.status_code == 403


@pytest.mark.asyncio
async def test_admin_reward_claim_list_includes_campaign_and_customer_details(
    client, db, admin_h
):
    customer = Customer(
        full_name="Claims List Customer",
        telegram_id=123456789,
        telegram_username="claims_customer",
        phone="+251911000000",
    )
    customer, campaign = await _create_personal_gift(db, customer=customer)

    assigned = await _assign(client, admin_h, campaign.id, customer.id)
    assert assigned.status_code == 200, assigned.text

    response = await client.get(
        f"{API}/admin/reward-claims",
        headers=admin_h,
    )

    assert response.status_code == 200, response.text
    claims = response.json()
    claim = next(
        item for item in claims if item["id"] == assigned.json()["id"]
    )

    assert claim["campaign_id"] == str(campaign.id)
    assert claim["campaign_name"] == campaign.name
    assert claim["campaign_type"] == CampaignType.PERSONAL_GIFT.value
    assert claim["reward_type"] == "store_credit"
    assert claim["customer_full_name"] == customer.full_name
    assert claim["customer_telegram_id"] == customer.telegram_id
    assert claim["customer_telegram_username"] == customer.telegram_username
    assert claim["customer_phone"] == customer.phone
    assert claim["created_at"] is not None
    assert claim["qualified_at"] is None
