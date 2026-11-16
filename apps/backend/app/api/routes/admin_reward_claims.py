import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import Permission
from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
)
from app.schemas.reward_claim import (
    RewardClaimAdminOut,
    RewardClaimRejectIn,
)
from app.services.reward_claims import (
    approve_referral_claim,
    fulfill_referral_claim,
    reject_referral_claim,
)

router = APIRouter(
    prefix="/admin/reward-claims",
    tags=["admin: reward claims"],
    dependencies=[
        Depends(require_permission(Permission.CAMPAIGNS_MANAGE))
    ],
)


@router.get("", response_model=list[RewardClaimAdminOut])
async def list_referral_reward_claims(
    db: DbSession,
    status: RewardClaimStatus | None = None,
    campaign_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    stmt = (
        select(RewardClaim)
        .join(RewardCampaign, RewardCampaign.id == RewardClaim.campaign_id)
        .where(RewardCampaign.campaign_type == CampaignType.REFERRAL)
        .order_by(RewardClaim.claimed_at.desc())
    )

    if status is not None:
        stmt = stmt.where(RewardClaim.status == status)
    if campaign_id is not None:
        stmt = stmt.where(RewardClaim.campaign_id == campaign_id)

    return (await db.scalars(stmt.limit(limit).offset(offset))).all()


async def _save_claim(db: DbSession, claim: RewardClaim):
    try:
        await db.commit()
        await db.refresh(claim)
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            409, "The reward claim could not be updated due to a data conflict."
        ) from exc

    return claim


@router.post("/{claim_id}/approve", response_model=RewardClaimAdminOut)
async def approve_claim(
    claim_id: uuid.UUID,
    db: DbSession,
    admin: CurrentAdmin,
):
    claim = await approve_referral_claim(db, claim_id, admin.id)
    return await _save_claim(db, claim)


@router.post("/{claim_id}/fulfill", response_model=RewardClaimAdminOut)
async def fulfill_claim(
    claim_id: uuid.UUID,
    db: DbSession,
    admin: CurrentAdmin,
):
    claim = await fulfill_referral_claim(db, claim_id, admin.id)
    return await _save_claim(db, claim)


@router.post("/{claim_id}/reject", response_model=RewardClaimAdminOut)
async def reject_claim(
    claim_id: uuid.UUID,
    payload: RewardClaimRejectIn,
    db: DbSession,
    admin: CurrentAdmin,
):
    claim = await reject_referral_claim(
        db, claim_id, admin.id, payload.reason
    )
    return await _save_claim(db, claim)
