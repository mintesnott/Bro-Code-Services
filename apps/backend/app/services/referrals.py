from datetime import UTC, datetime
from decimal import Decimal
import uuid

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Customer, Service, ServiceTransaction
from app.models.referral import reward_campaign_services
from app.models.rewards import (
    CampaignType,
    Referral,
    ReferralStatus,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
)
from app.schemas.service_transaction import ServiceTransactionCreate
from app.services.rewards import reserve_budget


ACTIVE_CLAIM_STATUSES = (
    RewardClaimStatus.RESERVED,
    RewardClaimStatus.APPROVED,
    RewardClaimStatus.REDEEMED,
    RewardClaimStatus.FULFILLED,
)


async def record_service_transaction(
    db: AsyncSession,
    payload: ServiceTransactionCreate,
    admin_id: uuid.UUID,
) -> tuple[ServiceTransaction, int, int]:
    """Record a completed service and qualify any eligible referrals.

    Returns:
        service transaction, number of referrals qualified,
        number of referral rewards issued.

    The caller owns the database commit.
    """

    customer = await db.get(Customer, payload.customer_id)
    if customer is None:
        raise HTTPException(404, "Customer not found.")

    service = await db.get(Service, payload.service_id)
    if service is None or not service.is_active:
        raise HTTPException(404, "Active service not found.")

    if payload.reference:
        existing = await db.scalar(
            select(ServiceTransaction.id).where(
                ServiceTransaction.reference == payload.reference
            )
        )
        if existing is not None:
            raise HTTPException(
                409,
                "A service transaction with this reference already exists.",
            )

    transaction = ServiceTransaction(
        customer_id=customer.id,
        service_id=service.id,
        created_by=admin_id,
        amount=payload.amount,
        currency=payload.currency,
        reference=payload.reference,
        note=payload.note,
    )
    db.add(transaction)
    await db.flush()

    # Keep the service record, but never qualify referrals for blocked customers.
    if customer.is_blocked:
        return transaction, 0, 0

    campaign_ids = (
        await db.scalars(
            select(RewardCampaign.id)
            .join(
                reward_campaign_services,
                reward_campaign_services.c.campaign_id == RewardCampaign.id,
            )
            .where(
                reward_campaign_services.c.service_id == service.id,
                RewardCampaign.campaign_type == CampaignType.REFERRAL,
                RewardCampaign.is_active.is_(True),
            )
        )
    ).all()

    qualified_count = 0
    rewards_issued = 0
    now = datetime.now(UTC)

    for campaign_id in campaign_ids:
        campaign = await db.scalar(
            select(RewardCampaign)
            .where(RewardCampaign.id == campaign_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if campaign is None or not campaign.is_active:
            continue

        if campaign.starts_at > now:
            continue

        if campaign.ends_at is not None and campaign.ends_at <= now:
            continue

        if payload.currency != campaign.currency:
            continue

        if (
            campaign.minimum_service_amount is not None
            and payload.amount < campaign.minimum_service_amount
        ):
            continue

        referral = await db.scalar(
            select(Referral)
            .where(
                Referral.campaign_id == campaign.id,
                Referral.referred_customer_id == customer.id,
                Referral.status == ReferralStatus.PENDING,
            )
            .with_for_update()
        )

        if referral is None:
            continue

        referral.status = ReferralStatus.QUALIFIED
        referral.qualified_at = now
        referral.qualifying_service_transaction_id = transaction.id
        qualified_count += 1

        qualified_referrals = await db.scalar(
            select(func.count(Referral.id)).where(
                Referral.campaign_id == campaign.id,
                Referral.referrer_customer_id == referral.referrer_customer_id,
                Referral.status.in_(
                    (
                        ReferralStatus.QUALIFIED,
                        ReferralStatus.REWARDED,
                    )
                ),
            )
        )

        if qualified_referrals < campaign.referrals_required:
            continue

        existing_claim = await db.scalar(
            select(RewardClaim.id).where(
                RewardClaim.campaign_id == campaign.id,
                RewardClaim.customer_id == referral.referrer_customer_id,
            )
        )

        if existing_claim is not None:
            continue

        claim_count = await db.scalar(
            select(func.count(RewardClaim.id)).where(
                RewardClaim.campaign_id == campaign.id,
                RewardClaim.status.in_(ACTIVE_CLAIM_STATUSES),
            )
        )

        if (
            campaign.max_claims is not None
            and claim_count >= campaign.max_claims
        ):
            continue

        reward_cost = campaign.reward_cost
        available_budget = (
            campaign.budget_limit
            - campaign.reserved_budget
            - campaign.spent_budget
        )

        if reward_cost > available_budget:
            continue

        claim = RewardClaim(
            campaign_id=campaign.id,
            customer_id=referral.referrer_customer_id,
            code_hash=None,
            status=RewardClaimStatus.RESERVED,
            reserved_cost=reward_cost,
            actual_cost=Decimal("0.00"),
            claimed_at=now,
            expires_at=campaign.ends_at,
        )
        db.add(claim)
        await db.flush()

        await reserve_budget(
            db,
            campaign.id,
            reward_cost,
            claim_id=claim.id,
            customer_id=referral.referrer_customer_id,
            created_by=admin_id,
            idempotency_key=f"referral-claim:{claim.id}:reserve",
            note="Referral campaign reward reservation",
        )

        await db.execute(
            Referral.__table__.update()
            .where(
                Referral.campaign_id == campaign.id,
                Referral.referrer_customer_id == referral.referrer_customer_id,
                Referral.status == ReferralStatus.QUALIFIED,
            )
            .values(status=ReferralStatus.REWARDED)
        )

        rewards_issued += 1

    return transaction, qualified_count, rewards_issued
