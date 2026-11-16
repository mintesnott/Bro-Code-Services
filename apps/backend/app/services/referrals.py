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


async def _issue_qualified_referral_rewards(
    db: AsyncSession,
    campaign: RewardCampaign,
    admin_id: uuid.UUID,
    now: datetime,
) -> int:
    """Retry reward issuance for every eligible referrer in this campaign."""

    referrer_ids = (
        await db.scalars(
            select(Referral.referrer_customer_id)
            .where(
                Referral.campaign_id == campaign.id,
                Referral.status.in_(
                    (ReferralStatus.QUALIFIED, ReferralStatus.REWARDED)
                ),
            )
            .group_by(Referral.referrer_customer_id)
            .having(func.count(Referral.id) >= campaign.referrals_required)
            .order_by(Referral.referrer_customer_id)
        )
    ).all()

    issued = 0

    for referrer_id in referrer_ids:
        existing_claim = await db.scalar(
            select(RewardClaim.id).where(
                RewardClaim.campaign_id == campaign.id,
                RewardClaim.customer_id == referrer_id,
                RewardClaim.status.in_(ACTIVE_CLAIM_STATUSES),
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
            break

        reward_cost = campaign.reward_cost
        available_budget = (
            campaign.budget_limit
            - campaign.reserved_budget
            - campaign.spent_budget
        )

        if reward_cost > available_budget:
            break

        claim = RewardClaim(
            campaign_id=campaign.id,
            customer_id=referrer_id,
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
            customer_id=referrer_id,
            created_by=admin_id,
            idempotency_key=f"referral-claim:{claim.id}:reserve",
            note="Referral campaign reward reservation",
        )

        issued += 1

    return issued


async def record_service_transaction(
    db: AsyncSession,
    payload: ServiceTransactionCreate,
    admin_id: uuid.UUID,
) -> tuple[ServiceTransaction, int, int]:
    """Record a completed service and process eligible referral rewards.

    Returns:
        service transaction, number of referrals newly qualified,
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

        # A blocked customer may trigger a retry, but can never qualify.
        # Currency and minimum amount apply to qualification, not retrying
        # previously qualified referrers.
        if (
            not customer.is_blocked
            and payload.currency == campaign.currency
            and (
                campaign.minimum_service_amount is None
                or payload.amount >= campaign.minimum_service_amount
            )
        ):
            referral = await db.scalar(
                select(Referral)
                .where(
                    Referral.campaign_id == campaign.id,
                    Referral.referred_customer_id == customer.id,
                    Referral.status == ReferralStatus.PENDING,
                )
                .with_for_update()
            )

            if referral is not None:
                referral.status = ReferralStatus.QUALIFIED
                referral.qualified_at = now
                referral.qualifying_service_transaction_id = transaction.id
                qualified_count += 1

        # This is deliberately independent of whether this transaction
        # qualified a new referral. It retries all eligible referrers.
        rewards_issued += await _issue_qualified_referral_rewards(
            db,
            campaign,
            admin_id,
            now,
        )

    return transaction, qualified_count, rewards_issued
