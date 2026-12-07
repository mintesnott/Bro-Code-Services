import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import Permission
from app.models import Customer
from app.models.rewards import (
    CampaignType,
    Referral,
    ReferralStatus,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
)
from app.schemas.reward_claim import (
    PersonalGiftAssignIn,
    RewardClaimAdminOut,
    RewardClaimListAdminOut,
    RewardDeliveryAdminOut,
    RewardDeliveryConfirmIn,
)
from app.services.personal_gifts import assign_personal_gift
from app.services.reward_claims import confirm_reward_delivery

router = APIRouter(
    prefix="/admin/reward-claims",
    tags=["admin: reward claims"],
    dependencies=[
        Depends(require_permission(Permission.CAMPAIGNS_MANAGE))
    ],
)


@router.get("", response_model=list[RewardClaimListAdminOut])
async def list_reward_claims(
    db: DbSession,
    status: RewardClaimStatus | None = None,
    campaign_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    stmt = (
        select(
            RewardClaim,
            RewardCampaign.name,
            RewardCampaign.campaign_type,
            RewardCampaign.reward_type,
            RewardCampaign.referrals_required,
            Customer.full_name,
            Customer.telegram_id,
            Customer.telegram_username,
            Customer.phone,
        )
        .join(RewardCampaign, RewardCampaign.id == RewardClaim.campaign_id)
        .join(Customer, Customer.id == RewardClaim.customer_id)
        .where(RewardCampaign.campaign_type != CampaignType.LUCKY_DRAW)
        .order_by(RewardClaim.claimed_at.desc())
    )

    if status is not None:
        stmt = stmt.where(RewardClaim.status == status)
    if campaign_id is not None:
        stmt = stmt.where(RewardClaim.campaign_id == campaign_id)

    rows = (
        await db.execute(stmt.limit(limit).offset(offset))
    ).all()

    referral_qualified_at = {}
    referral_campaign_ids = {
        claim.campaign_id
        for claim, _, campaign_type, _, _, _, _, _, _ in rows
        if campaign_type == CampaignType.REFERRAL
    }
    referral_customer_ids = {
        claim.customer_id
        for claim, _, campaign_type, _, _, _, _, _, _ in rows
        if campaign_type == CampaignType.REFERRAL
    }

    if referral_campaign_ids and referral_customer_ids:
        referrals = await db.scalars(
            select(Referral)
            .where(
                Referral.campaign_id.in_(referral_campaign_ids),
                Referral.referrer_customer_id.in_(referral_customer_ids),
                Referral.status.in_(
                    (ReferralStatus.QUALIFIED, ReferralStatus.REWARDED)
                ),
                Referral.qualified_at.is_not(None),
            )
            .order_by(Referral.qualified_at.asc())
        )
        grouped_referrals = {}
        for referral in referrals:
            key = (referral.campaign_id, referral.referrer_customer_id)
            grouped_referrals.setdefault(key, []).append(referral.qualified_at)

        for (
            claim,
            _,
            campaign_type,
            _,
            referrals_required,
            *_,
        ) in rows:
            if campaign_type == CampaignType.REFERRAL:
                timestamps = grouped_referrals.get(
                    (claim.campaign_id, claim.customer_id), []
                )
                if referrals_required and len(timestamps) >= referrals_required:
                    referral_qualified_at[
                        (claim.campaign_id, claim.customer_id)
                    ] = timestamps[referrals_required - 1]

    result = []
    for (
        claim,
        campaign_name,
        campaign_type,
        reward_type,
        _,
        customer_full_name,
        customer_telegram_id,
        customer_telegram_username,
        customer_phone,
    ) in rows:
        qualified_at = None
        if campaign_type == CampaignType.MILESTONE:
            qualified_at = claim.claimed_at
        elif campaign_type == CampaignType.REFERRAL:
            qualified_at = referral_qualified_at.get(
                (claim.campaign_id, claim.customer_id)
            )

        result.append(
            RewardClaimListAdminOut(
                **RewardClaimAdminOut.model_validate(claim).model_dump(),
                campaign_name=campaign_name,
                campaign_type=campaign_type.value,
                reward_type=reward_type.value,
                customer_full_name=customer_full_name,
                customer_telegram_id=customer_telegram_id,
                customer_telegram_username=customer_telegram_username,
                customer_phone=customer_phone,
                created_at=claim.created_at,
                qualified_at=qualified_at,
            )
        )

    return result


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
    "/personal-gifts/{campaign_id}/assign",
    response_model=RewardClaimAdminOut,
)
async def assign_personal_gift_to_customer(
    campaign_id: uuid.UUID,
    payload: PersonalGiftAssignIn,
    db: DbSession,
    admin: CurrentAdmin,
):
    claim = await assign_personal_gift(
        db,
        campaign_id=campaign_id,
        customer_id=payload.customer_id,
        admin_id=admin.id,
    )
    return await _save_claim(db, claim)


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
        payload.delivery_details,
    )
    return await _save_claim(db, claim)
