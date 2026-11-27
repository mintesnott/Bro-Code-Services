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
    RewardDeliveryConfirmIn,
    RewardDeliveryAdminOut,
)
from app.services.reward_claims import (
    approve_referral_claim,
    fulfill_referral_claim,
    reject_referral_claim,
    confirm_reward_delivery,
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


@router.get("/deliveries", response_model=list[RewardDeliveryAdminOut])
async def list_reward_deliveries(
    db: DbSession,
    status: str | None = Query(default="pending"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    from app.models.rewards import RewardDelivery

    stmt = (
        select(RewardDelivery)
        .order_by(RewardDelivery.created_at.desc())
    )
    if status is not None:
        if status not in ("pending", "delivered", "cancelled"):
            raise HTTPException(422, "Invalid delivery status.")
        stmt = stmt.where(RewardDelivery.status == status)

    return (await db.scalars(stmt.limit(limit).offset(offset))).all()


@router.get("/deliveries/{claim_id}", response_model=RewardDeliveryAdminOut)
async def get_reward_delivery(claim_id: uuid.UUID, db: DbSession):
    from app.models.rewards import RewardDelivery

    delivery = await db.scalar(
        select(RewardDelivery).where(RewardDelivery.claim_id == claim_id)
    )
    if delivery is None:
        raise HTTPException(404, "Reward delivery task not found.")
    return delivery


@router.post(
    "/{claim_id}/confirm-delivery",
    response_model=RewardClaimAdminOut,
)
async def confirm_claim_delivery(
    claim_id: uuid.UUID,
    payload: RewardDeliveryConfirmIn,
    db: DbSession,
    admin: CurrentAdmin,
):
    claim = await confirm_reward_delivery(
        db,
        claim_id,
        admin.id,
        payload.delivery_reference,
        payload.delivery_notes,
    )
    return await _save_claim(db, claim)
