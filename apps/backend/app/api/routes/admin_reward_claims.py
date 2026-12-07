import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import Permission
from app.models import Customer
from app.models.order import Order, OrderStatus
from app.models.rewards import (
    CampaignType,
    Referral,
    ReferralStatus,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
)
from app.schemas.reward_claim import (
    MilestoneProgressAdminOut,
    PersonalGiftAssignIn,
    ReferralProgressAdminOut,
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


@router.get(
    "/referrals",
    response_model=list[ReferralProgressAdminOut],
)
async def list_referral_progress(
    db: DbSession,
    campaign_id: uuid.UUID | None = None,
    status: ReferralStatus | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    referrer = aliased(Customer)
    referred = aliased(Customer)
    qualified_referral = aliased(Referral)

    qualified_count = (
        select(func.count(qualified_referral.id))
        .where(
            qualified_referral.campaign_id == Referral.campaign_id,
            qualified_referral.referrer_customer_id
            == Referral.referrer_customer_id,
            qualified_referral.status.in_(
                [ReferralStatus.QUALIFIED, ReferralStatus.REWARDED]
            ),
        )
        .correlate(Referral)
        .scalar_subquery()
    )

    stmt = (
        select(
            Referral,
            RewardCampaign,
            referrer,
            referred,
            qualified_count.label("referrer_qualified_count"),
        )
        .join(RewardCampaign, RewardCampaign.id == Referral.campaign_id)
        .join(referrer, referrer.id == Referral.referrer_customer_id)
        .join(referred, referred.id == Referral.referred_customer_id)
        .order_by(Referral.created_at.desc(), Referral.id.desc())
    )

    if campaign_id is not None:
        stmt = stmt.where(Referral.campaign_id == campaign_id)
    if status is not None:
        stmt = stmt.where(Referral.status == status)

    rows = (await db.execute(stmt.limit(limit).offset(offset))).all()
    if not rows:
        return []

    campaign_ids = {row[0].campaign_id for row in rows}
    referrer_ids = {row[0].referrer_customer_id for row in rows}

    claims = (
        await db.scalars(
            select(RewardClaim)
            .where(
                RewardClaim.campaign_id.in_(campaign_ids),
                RewardClaim.customer_id.in_(referrer_ids),
            )
            .order_by(
                RewardClaim.claimed_at.desc(),
                RewardClaim.id.desc(),
            )
        )
    ).all()

    latest_claims = {}
    for claim in claims:
        latest_claims.setdefault(
            (claim.campaign_id, claim.customer_id), claim
        )

    result = []
    for referral, campaign, referrer_customer, referred_customer, count in rows:
        claim = latest_claims.get(
            (referral.campaign_id, referral.referrer_customer_id)
        )
        result.append(
            {
                "id": referral.id,
                "campaign_id": campaign.id,
                "campaign_name": campaign.name,
                "referrals_required": campaign.referrals_required,
                "referral_status": referral.status.value,
                "created_at": referral.created_at,
                "qualified_at": referral.qualified_at,
                "qualifying_order_id": referral.qualifying_order_id,
                "referrer_customer_id": referrer_customer.id,
                "referrer_full_name": referrer_customer.full_name,
                "referrer_telegram_id": referrer_customer.telegram_id,
                "referrer_telegram_username": (
                    referrer_customer.telegram_username
                ),
                "referrer_phone": referrer_customer.phone,
                "referred_customer_id": referred_customer.id,
                "referred_full_name": referred_customer.full_name,
                "referred_telegram_id": referred_customer.telegram_id,
                "referred_telegram_username": (
                    referred_customer.telegram_username
                ),
                "referred_phone": referred_customer.phone,
                "referrer_qualified_count": count,
                "reward_claim": (
                    {
                        "id": claim.id,
                        "status": claim.status,
                        "reserved_cost": claim.reserved_cost,
                        "actual_cost": claim.actual_cost,
                        "claimed_at": claim.claimed_at,
                    }
                    if claim is not None
                    else None
                ),
            }
        )

    return result

@router.get(
    "/milestones",
    response_model=list[MilestoneProgressAdminOut],
)
async def list_milestone_progress(
    db: DbSession,
    campaign_id: uuid.UUID | None = None,
    is_active: bool | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    campaign_filters = [
        RewardCampaign.campaign_type == CampaignType.MILESTONE,
        RewardCampaign.minimum_paid_orders >= 1,
    ]
    if campaign_id is not None:
        campaign_filters.append(RewardCampaign.id == campaign_id)
    if is_active is not None:
        campaign_filters.append(RewardCampaign.is_active.is_(is_active))

    campaign_order_window = (
        func.row_number()
        .over(
            partition_by=(Order.customer_id, RewardCampaign.id),
            order_by=(Order.completed_at, Order.id),
        )
        .label("completion_rank")
    )
    customer_order_count = (
        func.count(Order.id)
        .over(partition_by=(Order.customer_id, RewardCampaign.id))
        .label("completed_order_count")
    )

    ranked_orders = (
        select(
            RewardCampaign.id.label("campaign_id"),
            Order.customer_id.label("customer_id"),
            Order.id.label("order_id"),
            Order.completed_at.label("completed_at"),
            campaign_order_window,
            customer_order_count,
        )
        .join(
            Order,
            (Order.status == OrderStatus.COMPLETED)
            & Order.completed_at.is_not(None)
            & (Order.completed_at >= RewardCampaign.starts_at)
            & (Order.currency == RewardCampaign.currency),
        )
        .join(Customer, Customer.id == Order.customer_id)
        .where(
            *campaign_filters,
            Customer.is_blocked.is_(False),
        )
        .where(
            (RewardCampaign.ends_at.is_(None))
            | (Order.completed_at < RewardCampaign.ends_at)
        )
        .subquery()
    )

    stmt = (
        select(
            RewardCampaign,
            Customer,
            ranked_orders.c.order_id,
            ranked_orders.c.completed_at,
            ranked_orders.c.completed_order_count,
        )
        .join(
            ranked_orders,
            ranked_orders.c.campaign_id == RewardCampaign.id,
        )
        .join(Customer, Customer.id == ranked_orders.c.customer_id)
        .where(
            (ranked_orders.c.completion_rank == RewardCampaign.minimum_paid_orders)
            | (
                (ranked_orders.c.completed_order_count < RewardCampaign.minimum_paid_orders)
                & (
                    ranked_orders.c.completion_rank
                    == ranked_orders.c.completed_order_count
                )
            )
        )
        .order_by(
            RewardCampaign.name,
            ranked_orders.c.completed_at,
            Customer.id,
        )
    )

    rows = (
        await db.execute(stmt.limit(limit).offset(offset))
    ).all()
    if not rows:
        return []

    campaign_ids = {row[0].id for row in rows}
    customer_ids = {row[1].id for row in rows}

    claims = (
        await db.scalars(
            select(RewardClaim)
            .where(
                RewardClaim.campaign_id.in_(campaign_ids),
                RewardClaim.customer_id.in_(customer_ids),
            )
            .order_by(RewardClaim.claimed_at.desc(), RewardClaim.id.desc())
        )
    ).all()

    latest_claims = {}
    for claim in claims:
        latest_claims.setdefault((claim.campaign_id, claim.customer_id), claim)

    allocated_statuses = [
        RewardClaimStatus.RESERVED,
        RewardClaimStatus.APPROVED,
        RewardClaimStatus.AWARDED,
        RewardClaimStatus.REDEEMED,
        RewardClaimStatus.FULFILLED,
    ]
    winner_counts = dict(
        (
            await db.execute(
                select(
                    RewardClaim.campaign_id,
                    func.count(RewardClaim.id),
                )
                .where(
                    RewardClaim.campaign_id.in_(campaign_ids),
                    RewardClaim.status.in_(allocated_statuses),
                )
                .group_by(RewardClaim.campaign_id)
            )
        ).all()
    )

    result = []
    for campaign, customer, progress_order_id, progress_completed_at, completed_count in rows:
        claim = latest_claims.get((campaign.id, customer.id))
        reached_threshold = completed_count >= campaign.minimum_paid_orders
        allocated_count = winner_counts.get(campaign.id, 0)
        remaining_budget = (
            campaign.budget_limit
            - campaign.reserved_budget
            - campaign.spent_budget
        )

        if claim is not None:
            allocation_status = (
                "allocated"
                if claim.status in allocated_statuses
                else "claim_exists"
            )
        elif (
            campaign.max_winners is not None
            and allocated_count >= campaign.max_winners
        ):
            allocation_status = "winner_limit_reached"
        elif not campaign.is_active:
            allocation_status = "campaign_inactive"
        elif (
            reached_threshold
            and campaign.reward_cost > remaining_budget
        ):
            allocation_status = "budget_blocked"
        elif reached_threshold:
            allocation_status = "awaiting_allocation"
        else:
            allocation_status = "in_progress"

        result.append(
            {
                "campaign_id": campaign.id,
                "campaign_name": campaign.name,
                "currency": campaign.currency,
                "is_active": campaign.is_active,
                "minimum_paid_orders": campaign.minimum_paid_orders,
                "budget_limit": campaign.budget_limit,
                "reserved_budget": campaign.reserved_budget,
                "spent_budget": campaign.spent_budget,
                "customer_id": customer.id,
                "customer_full_name": customer.full_name,
                "customer_telegram_id": customer.telegram_id,
                "customer_telegram_username": customer.telegram_username,
                "customer_phone": customer.phone,
                "completed_order_count": completed_count,
                "qualifying_order_id": (
                    progress_order_id if reached_threshold else None
                ),
                "qualified_at": (
                    progress_completed_at if reached_threshold else None
                ),
                "reward_claim": (
                    {
                        "id": claim.id,
                        "status": claim.status,
                        "reserved_cost": claim.reserved_cost,
                        "actual_cost": claim.actual_cost,
                        "claimed_at": claim.claimed_at,
                    }
                    if claim is not None
                    else None
                ),
                "allocation_status": allocation_status,
            }
        )

    return result
