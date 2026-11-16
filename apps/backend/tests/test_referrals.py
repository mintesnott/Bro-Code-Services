from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.models import AdminUser, Customer, Service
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


async def _setup_referral_case(
    db,
    *,
    budget=Decimal("100.00"),
    max_claims=None,
    referrals_required=1,
):
    admin = AdminUser(
        email="referral-test@example.local",
        full_name="Referral Test Admin",
        password_hash="test-hash",
        role="super_admin",
    )

    referrer = Customer(full_name="Referrer")
    referred = Customer(full_name="Referred")
    unrelated = Customer(full_name="Unrelated")
    blocked = Customer(full_name="Blocked", is_blocked=True)

    service = Service(name="Referral Test Service", is_active=True)

    now = datetime.now(UTC)
    campaign = RewardCampaign(
        name="Referral Test Campaign",
        campaign_type=CampaignType.REFERRAL,
        reward_type=RewardType.FREE_ADDON,
        reward_value=Decimal("1.00"),
        reward_cost=Decimal("10.00"),
        currency="ETB",
        referrals_required=referrals_required,
        minimum_service_amount=Decimal("5.00"),
        max_claims=max_claims,
        budget_limit=budget,
        reserved_budget=Decimal("0.00"),
        spent_budget=Decimal("0.00"),
        starts_at=now - timedelta(days=1),
        ends_at=now + timedelta(days=30),
        is_active=True,
        created_by=admin.id,
    )
    campaign.eligible_services = [service]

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


@pytest.mark.asyncio
async def test_qualifying_transaction_qualifies_referral_and_issues_reward(db):
    case = await _setup_referral_case(db)

    transaction, qualified, issued = await _record(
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
    assert case["referral"].status == ReferralStatus.QUALIFIED
    assert case["referral"].qualified_at is not None
    assert case["referral"].qualifying_service_transaction_id == transaction.id
    assert claim is not None
    assert claim.status == RewardClaimStatus.RESERVED
    assert claim.reserved_cost == Decimal("10.00")
    assert case["campaign"].reserved_budget == Decimal("10.00")


@pytest.mark.asyncio
async def test_budget_blocked_reward_is_retried_on_later_transaction(db):
    case = await _setup_referral_case(db, budget=Decimal("5.00"))

    _, qualified, issued = await _record(
        db, case, case["referred"]
    )

    await db.refresh(case["referral"])
    assert qualified == 1
    assert issued == 0
    assert case["referral"].status == ReferralStatus.QUALIFIED

    case["campaign"].budget_limit = Decimal("100.00")
    await db.flush()

    # This transaction does not qualify the original referral.
    _, qualified_again, issued_again = await _record(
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
    assert case["campaign"].reserved_budget == Decimal("10.00")


@pytest.mark.asyncio
async def test_claim_limit_blocked_reward_is_retried_when_capacity_opens(db):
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

    _, qualified, issued = await _record(
        db, case, case["referred"]
    )

    await db.refresh(case["referral"])
    assert qualified == 1
    assert issued == 0
    assert case["referral"].status == ReferralStatus.QUALIFIED

    other_claim.status = RewardClaimStatus.CANCELLED
    await db.flush()

    _, qualified_again, issued_again = await _record(
        db, case, case["unrelated"]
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
    assert claim.status == RewardClaimStatus.RESERVED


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

    _, qualified, issued = await _record(
        db, case, case["blocked"]
    )

    await db.refresh(referral)

    assert qualified == 0
    assert issued == 0
    assert referral.status == ReferralStatus.PENDING
    assert referral.qualifying_service_transaction_id is None


@pytest.mark.asyncio
async def test_blocked_customer_transaction_can_trigger_existing_reward_retry(db):
    case = await _setup_referral_case(db, budget=Decimal("5.00"))

    _, qualified, issued = await _record(
        db, case, case["referred"]
    )
    assert qualified == 1
    assert issued == 0

    case["campaign"].budget_limit = Decimal("100.00")
    await db.flush()

    _, qualified_again, issued_again = await _record(
        db,
        case,
        case["blocked"],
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
    assert claim.status == RewardClaimStatus.RESERVED


@pytest.mark.asyncio
async def test_referral_becomes_rewarded_only_after_claim_fulfillment(db):
    from app.services.reward_claims import (
        approve_referral_claim,
        fulfill_referral_claim,
    )
    from sqlalchemy import select

    case = await _setup_referral_case(db)

    _, qualified, issued = await _record(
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

    await db.refresh(case["referral"])
    assert case["referral"].status == ReferralStatus.QUALIFIED

    await approve_referral_claim(
        db,
        claim.id,
        case["admin"].id,
    )

    await db.refresh(case["referral"])
    assert case["referral"].status == ReferralStatus.QUALIFIED

    await fulfill_referral_claim(
        db,
        claim.id,
        case["admin"].id,
    )

    await db.refresh(case["referral"])
    assert case["referral"].status == ReferralStatus.REWARDED


@pytest.mark.asyncio
async def test_rejected_referral_claim_can_be_reissued_with_history_preserved(db):
    from sqlalchemy import select
    from app.services.reward_claims import reject_referral_claim

    case = await _setup_referral_case(db)

    _, qualified, issued = await _record(
        db, case, case["referred"]
    )
    assert qualified == 1
    assert issued == 1

    first_claim = await db.scalar(
        select(RewardClaim).where(
            RewardClaim.campaign_id == case["campaign"].id,
            RewardClaim.customer_id == case["referrer"].id,
        )
    )
    assert first_claim is not None

    await reject_referral_claim(
        db,
        first_claim.id,
        case["admin"].id,
        "First claim rejected for testing.",
    )

    _, _, second_issued = await _record(
        db,
        case,
        case["unrelated"],
        amount="1.00",
        currency="USD",
    )
    assert second_issued == 1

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

    assert len(claims) == 2

    second_claim = next(
        claim for claim in claims if claim.id != first_claim.id
    )
    assert first_claim.status == RewardClaimStatus.REJECTED
    assert second_claim.status == RewardClaimStatus.RESERVED

    await reject_referral_claim(
        db,
        second_claim.id,
        case["admin"].id,
        "Second claim rejected for testing.",
    )

    _, _, third_issued = await _record(
        db,
        case,
        case["unrelated"],
        amount="1.00",
        currency="USD",
    )
    assert third_issued == 1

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

    assert len(claims) == 3
    assert sum(
        claim.status == RewardClaimStatus.REJECTED
        for claim in claims
    ) == 2
    assert sum(
        claim.status == RewardClaimStatus.RESERVED
        for claim in claims
    ) == 1


@pytest.mark.asyncio
async def test_fulfilled_referral_claim_cannot_be_reissued(db):
    from sqlalchemy import select
    from app.services.reward_claims import (
        approve_referral_claim,
        fulfill_referral_claim,
    )

    case = await _setup_referral_case(db)

    _, qualified, issued = await _record(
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

    await approve_referral_claim(
        db, claim.id, case["admin"].id
    )
    await fulfill_referral_claim(
        db, claim.id, case["admin"].id
    )

    _, _, issued_again = await _record(
        db,
        case,
        case["unrelated"],
        amount="1.00",
        currency="USD",
    )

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

    assert issued_again == 0
    assert len(claims) == 1
    assert claims[0].status == RewardClaimStatus.FULFILLED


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
