from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import AdminUser, Customer, Service
from app.models.catalog import Category, Product
from app.models.order import InventoryStatus, Order, OrderItem, OrderStatus
from app.models.public_activity import PublicActivityOutbox
from app.models.rewards import (
    CampaignType,
    Referral,
    ReferralStatus,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
    RewardType,
)
from app.schemas.service_transaction import ServiceTransactionCreate
from app.services.referrals import record_service_transaction
from tests.helpers import API


async def _setup_referral_case(
    db,
    *,
    budget=Decimal("100.00"),
    max_claims=None,
    max_winners=10,
    referrals_required=1,
):
    admin = AdminUser(
        email="referral-test@example.local",
        full_name="Referral Test Admin",
        password_hash="test-hash",
        role="super_admin",
    )

    referrer = Customer(full_name="Referrer", telegram_id=123456789)
    referred = Customer(full_name="Referred")
    unrelated = Customer(full_name="Unrelated")
    blocked = Customer(full_name="Blocked", is_blocked=True)

    service = Service(name="Referral Test Service", is_active=True)

    now = datetime.now(UTC)
    campaign = RewardCampaign(
        name="Referral Test Campaign",
        campaign_type=CampaignType.REFERRAL,
        reward_type=RewardType.STORE_CREDIT,
        reward_value=Decimal("1.00"),
        reward_cost=Decimal("10.00"),
        currency="ETB",
        referrals_required=referrals_required,
        minimum_qualifying_order_amount=Decimal("5.00"),
        max_claims=max_claims,
        max_winners=max_winners,
        budget_limit=budget,
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=30),
        is_active=True,
        created_by=admin.id,
    )

    category = Category(
        name="Referral Test Category",
        slug="referral-test-category",
    )
    db.add(category)
    await db.flush()

    product = Product(
        category_id=category.id,
        name="Referral Test Product",
        price=Decimal("10.00"),
        currency="ETB",
        is_active=True,
        stock_quantity=100,
        reserved_quantity=0,
    )
    db.add(product)
    await db.flush()

    campaign.eligible_products = [product]

    db.add_all([
        admin,
        referrer,
        referred,
        unrelated,
        blocked,
        service,
        campaign,
    ])
    await db.flush()

    referral = Referral(
        campaign_id=campaign.id,
        referrer_customer_id=referrer.id,
        referred_customer_id=referred.id,
        status=ReferralStatus.PENDING,
    )
    db.add(referral)
    await db.flush()

    return {
        "admin": admin,
        "referrer": referrer,
        "referred": referred,
        "unrelated": unrelated,
        "blocked": blocked,
        "service": service,
        "product": product,
        "campaign": campaign,
        "referral": referral,
    }


async def _record(db, case, customer, *, amount="10.00", currency="ETB"):
    payload = ServiceTransactionCreate(
        customer_id=customer.id,
        service_id=case["service"].id,
        amount=Decimal(amount),
        currency=currency,
    )
    return await record_service_transaction(
        db,
        payload,
        case["admin"].id,
    )


async def _record_order(
    db,
    case,
    customer,
    *,
    amount="10.00",
    currency="ETB",
    product=None,
    completed_at=None,
    qualify=True,
):
    from app.services.referrals import qualify_referrals_for_completed_order

    now = datetime.now(UTC)
    order = Order(
        order_number=f"REF-{__import__('uuid').uuid4().hex[:12]}",
        customer_id=customer.id,
        status=OrderStatus.COMPLETED,
        completed_at=completed_at if completed_at is not None else now,
        subtotal_amount=Decimal(amount),
        discount_amount=Decimal("0.00"),
        total_amount=Decimal(amount),
        expires_at=now + timedelta(days=1),
        inventory_status=InventoryStatus.NOT_APPLICABLE,
        currency=currency,
    )
    db.add(order)
    await db.flush()

    selected_product = product or case["product"]
    db.add(
        OrderItem(
            order_id=order.id,
            product_id=selected_product.id,
            product_name=selected_product.name,
            unit_price=selected_product.price,
            quantity=1,
        )
    )
    await db.flush()

    if not qualify:
        return order, 0, 0

    qualified, issued = await qualify_referrals_for_completed_order(db, order)
    return order, qualified, issued


@pytest.mark.asyncio
async def test_qualifying_transaction_qualifies_referral_and_issues_reward(db):
    case = await _setup_referral_case(db)

    transaction, qualified, issued = await _record_order(
        db, case, case["referred"]
    )

    await db.refresh(case["referral"])
    await db.refresh(case["campaign"])

    claim = await db.scalar(
        __import__("sqlalchemy").select(RewardClaim).where(
            RewardClaim.campaign_id == case["campaign"].id,
            RewardClaim.customer_id == case["referrer"].id,
        )
    )

    assert qualified == 1
    assert issued == 1
    assert case["referral"].status == ReferralStatus.REWARDED
    assert case["referral"].qualified_at is not None
    assert case["referral"].qualifying_order_id == transaction.id
    assert claim is not None
    assert claim.status == RewardClaimStatus.FULFILLED
    assert claim.reserved_cost == Decimal("10.00")
    assert case["campaign"].reserved_budget == Decimal("0.00")
    assert case["campaign"].spent_budget == Decimal("10.00")


@pytest.mark.asyncio
async def test_budget_blocked_reward_is_retried_on_later_transaction(db):
    from sqlalchemy import func, select

    from app.models.reward_notification import RewardCustomerNotificationOutbox
    case = await _setup_referral_case(db, budget=Decimal("5.00"))

    _, qualified, issued = await _record_order(
        db, case, case["referred"]
    )

    await db.refresh(case["referral"])
    assert qualified == 1
    assert issued == 0
    assert case["referral"].status == ReferralStatus.QUALIFIED
    notification_count = await db.scalar(
        select(func.count(RewardCustomerNotificationOutbox.id)).where(
            RewardCustomerNotificationOutbox.event_type == "referral_reward_issued"
        )
    )
    assert notification_count == 0

    case["campaign"].budget_limit = Decimal("100.00")
    await db.flush()

    # This transaction does not qualify the original referral.
    _, qualified_again, issued_again = await _record_order(
        db,
        case,
        case["unrelated"],
        amount="1.00",
        currency="USD",
    )

    await db.refresh(case["campaign"])

    claim = await db.scalar(
        __import__("sqlalchemy").select(RewardClaim).where(
            RewardClaim.campaign_id == case["campaign"].id,
            RewardClaim.customer_id == case["referrer"].id,
        )
    )

    assert qualified_again == 0
    assert issued_again == 1
    assert claim is not None
    assert claim.status == RewardClaimStatus.FULFILLED
    assert case["campaign"].reserved_budget == Decimal("0.00")
    assert case["campaign"].spent_budget == Decimal("10.00")
    notification_count = await db.scalar(
        select(func.count(RewardCustomerNotificationOutbox.id)).where(
            RewardCustomerNotificationOutbox.event_type == "referral_reward_issued"
        )
    )
    assert notification_count == 1


@pytest.mark.asyncio
async def test_referral_uses_completion_time_when_processed_after_campaign_end(db):
    case = await _setup_referral_case(db)
    completed_at = datetime.now(UTC) - timedelta(days=2)

    case["campaign"].starts_at = completed_at - timedelta(days=1)
    case["campaign"].ends_at = completed_at + timedelta(days=1)
    await db.flush()

    order, qualified, issued = await _record_order(
        db,
        case,
        case["referred"],
        completed_at=completed_at,
    )

    await db.refresh(case["referral"])
    claim = await db.scalar(
        __import__("sqlalchemy").select(RewardClaim).where(
            RewardClaim.campaign_id == case["campaign"].id,
            RewardClaim.customer_id == case["referrer"].id,
        )
    )

    assert datetime.now(UTC) >= case["campaign"].ends_at
    assert qualified == 1
    assert issued == 1
    assert case["referral"].status == ReferralStatus.REWARDED
    assert case["referral"].qualified_at == completed_at
    assert case["referral"].qualifying_order_id == order.id
    assert claim is not None
    assert claim.status == RewardClaimStatus.FULFILLED
    assert claim.claimed_at > completed_at


@pytest.mark.asyncio
async def test_order_completed_exactly_at_referral_campaign_start_qualifies(db):
    case = await _setup_referral_case(db)
    completed_at = datetime.now(UTC)

    case["campaign"].starts_at = completed_at
    case["campaign"].ends_at = completed_at + timedelta(days=1)
    await db.flush()

    order, qualified, issued = await _record_order(
        db,
        case,
        case["referred"],
        completed_at=completed_at,
    )

    await db.refresh(case["referral"])

    assert qualified == 1
    assert issued == 1
    assert case["referral"].status == ReferralStatus.REWARDED
    assert case["referral"].qualified_at == completed_at
    assert case["referral"].qualifying_order_id == order.id


@pytest.mark.asyncio
async def test_order_completed_before_referral_campaign_does_not_qualify(db):
    case = await _setup_referral_case(db)
    completed_at = datetime.now(UTC) - timedelta(days=2)

    case["campaign"].starts_at = completed_at + timedelta(days=1)
    await db.flush()

    _, qualified, issued = await _record_order(
        db,
        case,
        case["referred"],
        completed_at=completed_at,
    )

    await db.refresh(case["referral"])

    assert qualified == 0
    assert issued == 0
    assert case["referral"].status == ReferralStatus.PENDING
    assert case["referral"].qualified_at is None


@pytest.mark.asyncio
async def test_order_completed_exactly_at_referral_campaign_end_does_not_qualify(
    db,
):
    case = await _setup_referral_case(db)
    completed_at = case["campaign"].ends_at

    _, qualified, issued = await _record_order(
        db,
        case,
        case["referred"],
        completed_at=completed_at,
    )

    await db.refresh(case["referral"])

    assert qualified == 0
    assert issued == 0
    assert case["referral"].status == ReferralStatus.PENDING
    assert case["referral"].qualified_at is None


@pytest.mark.asyncio
async def test_referral_order_without_completion_timestamp_does_not_qualify(db):
    case = await _setup_referral_case(db)

    order, _, _ = await _record_order(
        db,
        case,
        case["referred"],
        qualify=False,
    )
    order.completed_at = None
    await db.flush()

    from app.services.referrals import qualify_referrals_for_completed_order

    qualified, issued = await qualify_referrals_for_completed_order(db, order)

    await db.refresh(case["referral"])

    assert qualified == 0
    assert issued == 0
    assert case["referral"].status == ReferralStatus.PENDING
    assert case["referral"].qualified_at is None


@pytest.mark.asyncio
async def test_max_claims_does_not_limit_referral_rewards(db):
    case = await _setup_referral_case(
        db,
        budget=Decimal("100.00"),
        max_claims=1,
    )

    other_claim = RewardClaim(
        campaign_id=case["campaign"].id,
        customer_id=case["unrelated"].id,
        code_hash=None,
        status=RewardClaimStatus.RESERVED,
        reserved_cost=Decimal("10.00"),
        actual_cost=Decimal("0.00"),
        claimed_at=datetime.now(UTC),
        expires_at=case["campaign"].ends_at,
    )
    db.add(other_claim)
    await db.flush()

    _, qualified, issued = await _record_order(
        db, case, case["referred"]
    )

    await db.refresh(case["referral"])

    claim = await db.scalar(
        __import__("sqlalchemy").select(RewardClaim).where(
            RewardClaim.campaign_id == case["campaign"].id,
            RewardClaim.customer_id == case["referrer"].id,
        )
    )

    assert case["campaign"].max_claims == 1
    assert case["campaign"].max_winners == 10
    assert qualified == 1
    assert issued == 1
    assert case["referral"].status == ReferralStatus.REWARDED
    assert claim is not None
    assert claim.status == RewardClaimStatus.FULFILLED

@pytest.mark.asyncio
async def test_blocked_customer_cannot_qualify_own_referral(db):
    case = await _setup_referral_case(db)

    referral = Referral(
        campaign_id=case["campaign"].id,
        referrer_customer_id=case["referrer"].id,
        referred_customer_id=case["blocked"].id,
        status=ReferralStatus.PENDING,
    )
    db.add(referral)
    await db.flush()

    _, qualified, issued = await _record_order(
        db, case, case["blocked"]
    )

    await db.refresh(referral)

    assert qualified == 0
    assert issued == 0
    assert referral.status == ReferralStatus.PENDING
    assert referral.qualifying_service_transaction_id is None


@pytest.mark.asyncio
async def test_unrelated_customer_order_can_trigger_existing_reward_retry(db):
    case = await _setup_referral_case(db, budget=Decimal("5.00"))

    _, qualified, issued = await _record_order(
        db, case, case["referred"]
    )
    assert qualified == 1
    assert issued == 0

    case["campaign"].budget_limit = Decimal("100.00")
    await db.flush()

    _, qualified_again, issued_again = await _record_order(
        db,
        case,
        case["unrelated"],
        amount="1.00",
    )

    claim = await db.scalar(
        __import__("sqlalchemy").select(RewardClaim).where(
            RewardClaim.campaign_id == case["campaign"].id,
            RewardClaim.customer_id == case["referrer"].id,
        )
    )

    assert qualified_again == 0
    assert issued_again == 1
    assert claim is not None
    assert claim.status == RewardClaimStatus.FULFILLED


@pytest.mark.asyncio
async def test_automatic_referral_reward_is_idempotent(db):
    from sqlalchemy import func, select

    from app.models.reward_notification import RewardCustomerNotificationOutbox
    from app.models.wallet import WalletAccount, WalletTransaction
    from app.services.referrals import qualify_referrals_for_completed_order

    case = await _setup_referral_case(db)

    order, qualified, issued = await _record_order(
        db, case, case["referred"]
    )

    assert qualified == 1
    assert issued == 1

    claim = await db.scalar(
        select(RewardClaim).where(
            RewardClaim.campaign_id == case["campaign"].id,
            RewardClaim.customer_id == case["referrer"].id,
        )
    )
    assert claim is not None
    assert claim.status == RewardClaimStatus.FULFILLED

    await db.refresh(case["referral"])
    await db.refresh(case["campaign"])
    assert case["referral"].status == ReferralStatus.REWARDED
    assert case["campaign"].reserved_budget == Decimal("0.00")
    assert case["campaign"].spent_budget == Decimal("10.00")

    wallet = await db.scalar(
        select(WalletAccount).where(
            WalletAccount.customer_id == case["referrer"].id,
            WalletAccount.currency == "ETB",
        )
    )
    assert wallet is not None
    assert wallet.balance == Decimal("1.00")

    wallet_entries = list(
        (
            await db.scalars(
                select(WalletTransaction).where(
                    WalletTransaction.wallet_account_id == wallet.id,
                    WalletTransaction.source_type == "campaign_reward",
                    WalletTransaction.source_id == claim.id,
                )
            )
        ).all()
    )
    assert len(wallet_entries) == 1
    assert wallet_entries[0].amount == Decimal("1.00")

    # Retrying qualification for the same completed order must not
    # create another claim or wallet credit.
    qualified_again, issued_again = await qualify_referrals_for_completed_order(
        db, order
    )
    assert qualified_again == 0
    assert issued_again == 0
    notification_count = await db.scalar(
        select(func.count(RewardCustomerNotificationOutbox.id)).where(
            RewardCustomerNotificationOutbox.claim_id == claim.id,
            RewardCustomerNotificationOutbox.event_type == "referral_reward_issued",
        )
    )
    assert notification_count == 1

    _, _, issued_again = await _record_order(
        db,
        case,
        case["unrelated"],
        amount="1.00",
        currency="USD",
    )
    assert issued_again == 0

    claims = list(
        (
            await db.scalars(
                select(RewardClaim).where(
                    RewardClaim.campaign_id == case["campaign"].id,
                    RewardClaim.customer_id == case["referrer"].id,
                )
            )
        ).all()
    )
    assert len(claims) == 1
    assert claims[0].status == RewardClaimStatus.FULFILLED

    await db.refresh(wallet)
    assert wallet.balance == Decimal("1.00")


@pytest.mark.asyncio
async def test_partial_unique_index_allows_history_but_blocks_duplicate_active_claims(db):
    from sqlalchemy import select

    case = await _setup_referral_case(db)
    now = datetime.now(UTC)

    rejected_claim = RewardClaim(
        campaign_id=case["campaign"].id,
        customer_id=case["referrer"].id,
        code_hash=None,
        status=RewardClaimStatus.REJECTED,
        reserved_cost=Decimal("0.00"),
        actual_cost=Decimal("0.00"),
        claimed_at=now,
        expires_at=case["campaign"].ends_at,
    )
    active_claim = RewardClaim(
        campaign_id=case["campaign"].id,
        customer_id=case["referrer"].id,
        code_hash=None,
        status=RewardClaimStatus.RESERVED,
        reserved_cost=Decimal("10.00"),
        actual_cost=Decimal("0.00"),
        claimed_at=now,
        expires_at=case["campaign"].ends_at,
    )

    db.add_all([rejected_claim, active_claim])
    await db.flush()

    stored_claims = list(
        (
            await db.scalars(
                select(RewardClaim).where(
                    RewardClaim.campaign_id == case["campaign"].id,
                    RewardClaim.customer_id == case["referrer"].id,
                )
            )
        ).all()
    )
    assert len(stored_claims) == 2

    duplicate_active_claim = RewardClaim(
        campaign_id=case["campaign"].id,
        customer_id=case["referrer"].id,
        code_hash=None,
        status=RewardClaimStatus.RESERVED,
        reserved_cost=Decimal("10.00"),
        actual_cost=Decimal("0.00"),
        claimed_at=now,
        expires_at=case["campaign"].ends_at,
    )

    db.add(duplicate_active_claim)

    with pytest.raises(IntegrityError):
        await db.flush()

    await db.rollback()


@pytest.mark.asyncio
async def test_duplicate_service_transaction_reference_is_rejected(db):
    case = await _setup_referral_case(db)

    payload = ServiceTransactionCreate(
        customer_id=case["unrelated"].id,
        service_id=case["service"].id,
        amount=Decimal("10.00"),
        currency="ETB",
        reference="BANK-REFERENCE-001",
    )

    await record_service_transaction(
        db, payload, case["admin"].id
    )

    with pytest.raises(HTTPException) as exc_info:
        await record_service_transaction(
            db, payload, case["admin"].id
        )

    assert exc_info.value.status_code == 409


@pytest.mark.asyncio
async def test_multiple_service_transactions_without_reference_are_allowed(db):
    case = await _setup_referral_case(db)

    first, _, _ = await _record(
        db, case, case["unrelated"]
    )
    second, _, _ = await _record(
        db, case, case["unrelated"]
    )

    assert first.id != second.id
    assert first.reference is None
    assert second.reference is None


@pytest.mark.asyncio
async def test_service_transaction_enqueues_sanitized_public_completion(db):
    case = await _setup_referral_case(db)
    payload = ServiceTransactionCreate(
        customer_id=case["unrelated"].id,
        service_id=case["service"].id,
        amount=Decimal("10.00"),
        currency="ETB",
        reference="PRIVATE-BANK-REFERENCE",
        note="Private staff note",
    )

    transaction, _, _ = await record_service_transaction(
        db, payload, case["admin"].id
    )

    event = await db.scalar(
        select(PublicActivityOutbox).where(
            PublicActivityOutbox.event_key
            == f"service_completed:{transaction.id}"
        )
    )
    assert event is not None
    assert event.event_type == "service_completed"
    assert event.payload["service_name"] == "Referral Test Service"
    assert event.payload["amount"] == "10.00"
    assert event.payload["currency"] == "ETB"
    assert "PRIVATE-BANK-REFERENCE" not in str(event.payload)
    assert "Private staff note" not in str(event.payload)
    assert str(case["unrelated"].id) not in str(event.payload)

    matching_events = await db.scalars(
        select(PublicActivityOutbox).where(
            PublicActivityOutbox.event_key
            == f"service_completed:{transaction.id}"
        )
    )
    assert len(list(matching_events)) == 1


@pytest.mark.asyncio
async def test_service_transaction_does_not_qualify_product_referral(db):
    case = await _setup_referral_case(db)

    transaction, qualified, issued = await _record(
        db, case, case["referred"]
    )

    await db.refresh(case["referral"])
    assert transaction is not None
    assert qualified == 0
    assert issued == 0
    assert case["referral"].status == ReferralStatus.PENDING
    assert case["referral"].qualifying_order_id is None


@pytest.mark.asyncio
async def test_referrals_required_counts_distinct_referred_customers(db):
    case = await _setup_referral_case(db, referrals_required=5)

    customers = [case["referred"]]
    for index in range(4):
        customer = Customer(full_name=f"Referred {index + 2}")
        db.add(customer)
        await db.flush()
        db.add(
            Referral(
                campaign_id=case["campaign"].id,
                referrer_customer_id=case["referrer"].id,
                referred_customer_id=customer.id,
                status=ReferralStatus.PENDING,
            )
        )
        await db.flush()
        customers.append(customer)

    for index, customer in enumerate(customers):
        _, qualified, issued = await _record_order(db, case, customer)
        assert qualified == 1
        assert issued == (1 if index == 4 else 0)

    claim = await db.scalar(
        __import__("sqlalchemy").select(RewardClaim).where(
            RewardClaim.campaign_id == case["campaign"].id,
            RewardClaim.customer_id == case["referrer"].id,
        )
    )
    assert claim is not None
    assert claim.status == RewardClaimStatus.FULFILLED


@pytest.mark.asyncio
async def test_multiple_orders_from_same_referred_customer_count_once(db):
    case = await _setup_referral_case(db, referrals_required=2)

    first_order, qualified, issued = await _record_order(
        db, case, case["referred"]
    )
    assert qualified == 1
    assert issued == 0

    _, qualified_again, issued_again = await _record_order(
        db, case, case["referred"]
    )

    await db.refresh(case["referral"])
    assert qualified_again == 0
    assert issued_again == 0
    assert case["referral"].qualifying_order_id == first_order.id
    assert case["referral"].status == ReferralStatus.QUALIFIED


@pytest.mark.asyncio
async def test_order_below_minimum_does_not_qualify_referral(db):
    case = await _setup_referral_case(db)

    _, qualified, issued = await _record_order(
        db, case, case["referred"], amount="4.99"
    )

    await db.refresh(case["referral"])
    assert qualified == 0
    assert issued == 0
    assert case["referral"].status == ReferralStatus.PENDING


@pytest.mark.asyncio
async def test_ineligible_product_does_not_qualify_referral(db):
    case = await _setup_referral_case(db)

    other_product = Product(
        category_id=case["product"].category_id,
        name="Other Product",
        price=Decimal("10.00"),
        currency="ETB",
        is_active=True,
        stock_quantity=100,
        reserved_quantity=0,
    )
    db.add(other_product)
    await db.flush()

    _, qualified, issued = await _record_order(
        db, case, case["referred"], product=other_product
    )

    await db.refresh(case["referral"])
    assert qualified == 0
    assert issued == 0
    assert case["referral"].status == ReferralStatus.PENDING


@pytest.mark.asyncio
async def test_final_referral_reward_deactivates_campaign_and_enqueues_one_event(db):
    from sqlalchemy import func, select

    from app.models.rewards import RewardCampaignEventOutbox

    case = await _setup_referral_case(db, max_winners=1)
    second_referrer = Customer(full_name="Second Referrer")
    second_referred = Customer(full_name="Second Referred")
    db.add_all([second_referrer, second_referred])
    await db.flush()

    second_referral = Referral(
        campaign_id=case["campaign"].id,
        referrer_customer_id=second_referrer.id,
        referred_customer_id=second_referred.id,
        status=ReferralStatus.PENDING,
    )
    db.add(second_referral)
    await db.flush()

    original_end = case["campaign"].ends_at

    _, qualified, issued = await _record_order(
        db, case, case["referred"]
    )

    await db.refresh(case["campaign"])
    await db.refresh(case["referral"])

    claim = await db.scalar(
        select(RewardClaim).where(
            RewardClaim.campaign_id == case["campaign"].id,
            RewardClaim.customer_id == case["referrer"].id,
        )
    )
    event_count = await db.scalar(
        select(func.count(RewardCampaignEventOutbox.id)).where(
            RewardCampaignEventOutbox.campaign_id == case["campaign"].id,
            RewardCampaignEventOutbox.event_type == "REWARDS_EXHAUSTED",
        )
    )

    assert qualified == 1
    assert issued == 1
    assert case["campaign"].is_active is False
    assert case["campaign"].ends_at == original_end
    assert claim is not None
    assert claim.status == RewardClaimStatus.FULFILLED
    assert case["referral"].status == ReferralStatus.REWARDED
    assert event_count == 1

    # A later qualifying order cannot allocate another reward or duplicate
    # the campaign exhaustion event.
    _, later_qualified, later_issued = await _record_order(
        db, case, second_referred
    )
    await db.refresh(second_referral)

    total_claims = await db.scalar(
        select(func.count(RewardClaim.id)).where(
            RewardClaim.campaign_id == case["campaign"].id,
            RewardClaim.status.in_(
                (
                    RewardClaimStatus.RESERVED,
                    RewardClaimStatus.APPROVED,
                    RewardClaimStatus.AWARDED,
                    RewardClaimStatus.REDEEMED,
                    RewardClaimStatus.FULFILLED,
                )
            ),
        )
    )
    event_count_after = await db.scalar(
        select(func.count(RewardCampaignEventOutbox.id)).where(
            RewardCampaignEventOutbox.campaign_id == case["campaign"].id,
            RewardCampaignEventOutbox.event_type == "REWARDS_EXHAUSTED",
        )
    )

    assert later_qualified == 0
    assert later_issued == 0
    assert second_referral.status == ReferralStatus.PENDING
    assert total_claims == 1
    assert event_count_after == 1


@pytest.mark.asyncio
async def test_referral_reward_slots_follow_first_qualification_time(db):
    from sqlalchemy import select

    from app.models.rewards import RewardCampaignEventOutbox

    case = await _setup_referral_case(db, max_winners=1)
    now = datetime.now(UTC)

    # The original referrer qualified first.
    case["referral"].status = ReferralStatus.QUALIFIED
    case["referral"].qualified_at = now - timedelta(minutes=2)

    second_referrer = Customer(full_name="Later Referrer")
    db.add(second_referrer)
    await db.flush()

    later_referral = Referral(
        campaign_id=case["campaign"].id,
        referrer_customer_id=second_referrer.id,
        referred_customer_id=case["unrelated"].id,
        status=ReferralStatus.QUALIFIED,
        qualified_at=now - timedelta(minutes=1),
    )
    db.add(later_referral)
    await db.flush()

    # This order triggers allocation retries without qualifying a new referral.
    _, qualified, issued = await _record_order(
        db, case, case["referred"]
    )

    first_claim = await db.scalar(
        select(RewardClaim).where(
            RewardClaim.campaign_id == case["campaign"].id,
            RewardClaim.customer_id == case["referrer"].id,
        )
    )
    later_claim = await db.scalar(
        select(RewardClaim).where(
            RewardClaim.campaign_id == case["campaign"].id,
            RewardClaim.customer_id == second_referrer.id,
        )
    )
    event = await db.scalar(
        select(RewardCampaignEventOutbox).where(
            RewardCampaignEventOutbox.campaign_id == case["campaign"].id,
            RewardCampaignEventOutbox.event_type == "REWARDS_EXHAUSTED",
        )
    )

    assert qualified == 0
    assert issued == 1
    assert first_claim is not None
    assert first_claim.status == RewardClaimStatus.FULFILLED
    assert later_claim is None
    assert event is not None
    assert case["campaign"].is_active is False


@pytest.mark.asyncio
async def test_concurrent_referral_allocations_respect_max_winners(
    db, session_factory
):
    import asyncio
    import uuid

    from sqlalchemy import func, select

    from app.models.rewards import RewardCampaignEventOutbox
    from app.services.referrals import qualify_referrals_for_completed_order

    case = await _setup_referral_case(db, max_winners=1)

    second_referrer = Customer(full_name="Concurrent Referrer")
    second_referred = Customer(full_name="Concurrent Referred")
    db.add_all([second_referrer, second_referred])
    await db.flush()

    db.add(
        Referral(
            campaign_id=case["campaign"].id,
            referrer_customer_id=second_referrer.id,
            referred_customer_id=second_referred.id,
            status=ReferralStatus.PENDING,
        )
    )
    await db.flush()

    campaign_id = case["campaign"].id
    product_id = case["product"].id
    customer_ids = [case["referred"].id, second_referred.id]

    # Persist shared setup before opening independent transactions.
    await db.commit()

    barrier = asyncio.Barrier(2)

    async def complete_order(customer_id):
        async with session_factory() as session:
            customer = await session.get(Customer, customer_id)
            product = await session.get(Product, product_id)

            now = datetime.now(UTC)
            order = Order(
                order_number=f"CR-{uuid.uuid4().hex[:12]}",
                customer_id=customer.id,
                status=OrderStatus.COMPLETED,
                completed_at=now,
                subtotal_amount=Decimal("10.00"),
                discount_amount=Decimal("0.00"),
                total_amount=Decimal("10.00"),
                expires_at=now + timedelta(days=1),
                inventory_status=InventoryStatus.NOT_APPLICABLE,
                currency="ETB",
            )
            session.add(order)
            await session.flush()

            session.add(
                OrderItem(
                    order_id=order.id,
                    product_id=product.id,
                    product_name=product.name,
                    unit_price=product.price,
                    quantity=1,
                )
            )
            await session.flush()

            # Both transactions reach this point before competing for
            # the campaign row lock.
            await barrier.wait()

            result = await qualify_referrals_for_completed_order(
                session, order
            )
            await session.commit()
            return result

    results = await asyncio.gather(
        *(complete_order(customer_id) for customer_id in customer_ids)
    )

    assert sum(issued for _, issued in results) == 1

    await db.refresh(case["campaign"])
    assert case["campaign"].is_active is False

    claim_count = await db.scalar(
        select(func.count(RewardClaim.id)).where(
            RewardClaim.campaign_id == campaign_id,
            RewardClaim.status.in_(
                (
                    RewardClaimStatus.RESERVED,
                    RewardClaimStatus.APPROVED,
                    RewardClaimStatus.AWARDED,
                    RewardClaimStatus.REDEEMED,
                    RewardClaimStatus.FULFILLED,
                )
            ),
        )
    )
    event_count = await db.scalar(
        select(func.count(RewardCampaignEventOutbox.id)).where(
            RewardCampaignEventOutbox.campaign_id == campaign_id,
            RewardCampaignEventOutbox.event_type == "REWARDS_EXHAUSTED",
        )
    )

    assert claim_count == 1
    assert event_count == 1



@pytest.mark.asyncio
async def test_admin_claim_list_uses_referral_threshold_qualification_time(
    client, db, admin_h
):
    case = await _setup_referral_case(db, referrals_required=2)

    _first_order, _, _ = await _record_order(
        db, case, case["referred"]
    )

    second_referred = Customer(full_name="Second Referred")
    db.add(second_referred)
    await db.flush()

    second_referral = Referral(
        campaign_id=case["campaign"].id,
        referrer_customer_id=case["referrer"].id,
        referred_customer_id=second_referred.id,
        status=ReferralStatus.PENDING,
    )
    db.add(second_referral)
    await db.flush()

    second_order, qualified, issued = await _record_order(
        db, case, second_referred
    )
    await db.refresh(second_referral)

    assert qualified == 1
    assert issued == 1
    assert second_referral.qualified_at is not None
    assert second_referral.qualifying_order_id == second_order.id

    reward_claim = await db.scalar(
        __import__("sqlalchemy").select(RewardClaim).where(
            RewardClaim.campaign_id == case["campaign"].id,
            RewardClaim.customer_id == case["referrer"].id,
        )
    )
    assert reward_claim is not None
    reward_claim.claimed_at = second_referral.qualified_at + timedelta(minutes=1)

    await db.commit()

    response = await client.get(
        f"{API}/admin/reward-claims",
        headers=admin_h,
    )

    assert response.status_code == 200, response.text
    claim = next(
        item
        for item in response.json()
        if item["campaign_id"] == str(case["campaign"].id)
        and item["customer_id"] == str(case["referrer"].id)
    )

    assert claim["campaign_type"] == CampaignType.REFERRAL.value
    api_qualified_at = datetime.fromisoformat(
        claim["qualified_at"]
    )
    api_claimed_at = datetime.fromisoformat(
        claim["claimed_at"]
    )
    assert api_qualified_at == second_referral.qualified_at
    assert api_qualified_at != api_claimed_at

@pytest.mark.asyncio
async def test_admin_referral_progress_shows_pending_and_rewarded_referrals(
    client, db, admin_h
):
    case = await _setup_referral_case(db)
    await db.commit()

    response = await client.get(
        f"{API}/admin/reward-claims/referrals",
        headers=admin_h,
    )

    assert response.status_code == 200, response.text
    pending = next(
        item
        for item in response.json()
        if item["id"] == str(case["referral"].id)
    )
    assert pending["campaign_id"] == str(case["campaign"].id)
    assert pending["campaign_name"] == case["campaign"].name
    assert pending["referrals_required"] == 1
    assert pending["referral_status"] == ReferralStatus.PENDING.value
    assert pending["referrer_customer_id"] == str(case["referrer"].id)
    assert pending["referred_customer_id"] == str(case["referred"].id)
    assert pending["referrer_qualified_count"] == 0
    assert pending["reward_claim"] is None

    order, qualified, issued = await _record_order(
        db, case, case["referred"]
    )
    await db.commit()

    assert qualified == 1
    assert issued == 1

    response = await client.get(
        f"{API}/admin/reward-claims/referrals",
        params={
            "campaign_id": str(case["campaign"].id),
            "status": ReferralStatus.REWARDED.value,
        },
        headers=admin_h,
    )

    assert response.status_code == 200, response.text
    rewarded = next(
        item
        for item in response.json()
        if item["id"] == str(case["referral"].id)
    )
    assert rewarded["referral_status"] == ReferralStatus.REWARDED.value
    assert rewarded["qualifying_order_id"] == str(order.id)
    assert rewarded["qualified_at"] is not None
    assert rewarded["referrer_qualified_count"] == 1
    assert rewarded["reward_claim"] is not None
    assert rewarded["reward_claim"]["status"] == (
        RewardClaimStatus.FULFILLED.value
    )


@pytest.mark.asyncio
async def test_support_cannot_access_admin_referral_progress(
    client, db, support_h
):
    await _setup_referral_case(db)
    await db.commit()

    response = await client.get(
        f"{API}/admin/reward-claims/referrals",
        headers=support_h,
    )

    assert response.status_code == 403
