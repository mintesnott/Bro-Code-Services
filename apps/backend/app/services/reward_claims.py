import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.rewards import (
    CampaignType,
    Referral,
    ReferralStatus,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
)
from app.services.rewards import release_budget, spend_budget


async def _lock_referral_claim(
    db: AsyncSession,
    claim_id: uuid.UUID,
) -> tuple[RewardCampaign, RewardClaim]:
    campaign_id = await db.scalar(
        select(RewardClaim.campaign_id).where(RewardClaim.id == claim_id)
    )
    if campaign_id is None:
        raise HTTPException(404, "Reward claim not found.")

    campaign = await db.scalar(
        select(RewardCampaign)
        .where(RewardCampaign.id == campaign_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if campaign is None:
        raise HTTPException(404, "Reward campaign not found.")

    if campaign.campaign_type != CampaignType.REFERRAL:
        raise HTTPException(
            409, "This endpoint only manages referral reward claims."
        )

    claim = await db.scalar(
        select(RewardClaim)
        .where(RewardClaim.id == claim_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if claim is None:
        raise HTTPException(404, "Reward claim not found.")

    return campaign, claim


async def approve_referral_claim(
    db: AsyncSession,
    claim_id: uuid.UUID,
    admin_id: uuid.UUID,
) -> RewardClaim:
    _, claim = await _lock_referral_claim(db, claim_id)

    if claim.status == RewardClaimStatus.APPROVED:
        return claim

    if claim.status != RewardClaimStatus.RESERVED:
        raise HTTPException(
            409, "Only reserved referral claims can be approved."
        )

    claim.status = RewardClaimStatus.APPROVED
    claim.approved_by = admin_id
    claim.approved_at = datetime.now(UTC)

    return claim


async def fulfill_referral_claim(
    db: AsyncSession,
    claim_id: uuid.UUID,
    admin_id: uuid.UUID,
) -> RewardClaim:
    campaign, claim = await _lock_referral_claim(db, claim_id)

    if claim.status == RewardClaimStatus.FULFILLED:
        return claim

    if claim.status != RewardClaimStatus.APPROVED:
        raise HTTPException(
            409, "Only approved referral claims can be fulfilled."
        )

    if claim.reserved_cost > 0:
        await spend_budget(
            db,
            campaign.id,
            claim.reserved_cost,
            claim_id=claim.id,
            customer_id=claim.customer_id,
            created_by=admin_id,
            idempotency_key=f"referral-claim:{claim.id}:spend",
            note="Referral reward fulfilled by admin",
        )

    now = datetime.now(UTC)
    claim.actual_cost = claim.reserved_cost
    claim.status = RewardClaimStatus.FULFILLED
    claim.fulfilled_by = admin_id
    claim.fulfilled_at = now

    await db.execute(
        update(Referral)
        .where(
            Referral.campaign_id == campaign.id,
            Referral.referrer_customer_id == claim.customer_id,
            Referral.status == ReferralStatus.QUALIFIED,
        )
        .values(status=ReferralStatus.REWARDED)
    )

    return claim


async def reject_referral_claim(
    db: AsyncSession,
    claim_id: uuid.UUID,
    admin_id: uuid.UUID,
    reason: str,
) -> RewardClaim:
    campaign, claim = await _lock_referral_claim(db, claim_id)

    if claim.status == RewardClaimStatus.REJECTED:
        return claim

    if claim.status not in (
        RewardClaimStatus.RESERVED,
        RewardClaimStatus.APPROVED,
    ):
        raise HTTPException(
            409, "Only reserved or approved referral claims can be rejected."
        )

    if claim.reserved_cost > 0:
        await release_budget(
            db,
            campaign.id,
            claim.reserved_cost,
            claim_id=claim.id,
            customer_id=claim.customer_id,
            created_by=admin_id,
            idempotency_key=f"referral-claim:{claim.id}:release",
            note="Referral reward rejected by admin",
        )

    claim.status = RewardClaimStatus.REJECTED
    claim.rejected_by = admin_id
    claim.rejected_at = datetime.now(UTC)
    claim.rejection_reason = reason

    return claim
