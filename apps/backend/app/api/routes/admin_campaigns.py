import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import Permission
from app.models.rewards import CampaignType, RewardCampaign, RewardTransaction
from app.models.service import Service
from app.schemas.rewards import (
    RewardCampaignCreate,
    RewardCampaignOut,
    RewardCampaignUpdate,
)
from app.services.rewards import reserve_budget

router = APIRouter(
    prefix="/admin/campaigns",
    tags=["admin: campaigns"],
    dependencies=[Depends(require_permission(Permission.CAMPAIGNS_MANAGE))],
)


async def _resolve_eligible_services(
    db: DbSession,
    campaign_type: CampaignType,
    service_ids: list[uuid.UUID],
) -> list[Service]:
    if campaign_type != CampaignType.REFERRAL:
        if service_ids:
            raise HTTPException(
                422, "Only referral campaigns can select eligible services"
            )
        return []

    if not service_ids:
        raise HTTPException(
            422, "Referral campaigns require at least one eligible service"
        )

    if len(service_ids) != len(set(service_ids)):
        raise HTTPException(422, "Duplicate eligible service IDs are not allowed")

    services = list((await db.scalars(
        select(Service).where(
            Service.id.in_(service_ids),
            Service.is_active.is_(True),
        )
    )).all())

    if len(services) != len(service_ids):
        raise HTTPException(
            422, "One or more selected services do not exist or are inactive"
        )

    return services


async def _lock_campaign(db: DbSession, campaign_id: uuid.UUID) -> RewardCampaign:
    campaign = await db.scalar(
        select(RewardCampaign)
        .where(RewardCampaign.id == campaign_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if campaign is None:
        raise HTTPException(404, "Campaign not found")
    return campaign


@router.post("", response_model=RewardCampaignOut, status_code=201)
async def create_campaign(
    payload: RewardCampaignCreate,
    db: DbSession,
    admin: CurrentAdmin,
):
    data = payload.model_dump(exclude={"eligible_service_ids"})
    data["currency"] = payload.currency.upper()
    eligible_services = await _resolve_eligible_services(
        db, payload.campaign_type, payload.eligible_service_ids
    )

    campaign = RewardCampaign(
        **data,
        created_by=admin.id,
        is_active=False,
    )
    campaign.eligible_services = eligible_services
    db.add(campaign)
    await db.commit()
    await db.refresh(campaign)
    return campaign


@router.get("", response_model=list[RewardCampaignOut])
async def list_campaigns(
    db: DbSession,
    campaign_type: CampaignType | None = None,
    is_active: bool | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    stmt = select(RewardCampaign).order_by(RewardCampaign.created_at.desc())

    if campaign_type is not None:
        stmt = stmt.where(RewardCampaign.campaign_type == campaign_type)
    if is_active is not None:
        stmt = stmt.where(RewardCampaign.is_active.is_(is_active))

    return (await db.scalars(stmt.limit(limit).offset(offset))).all()


@router.get("/{campaign_id}", response_model=RewardCampaignOut)
async def get_campaign(campaign_id: uuid.UUID, db: DbSession):
    campaign = await db.get(RewardCampaign, campaign_id)
    if campaign is None:
        raise HTTPException(404, "Campaign not found")
    return campaign


@router.patch("/{campaign_id}", response_model=RewardCampaignOut)
async def update_campaign(
    campaign_id: uuid.UUID,
    payload: RewardCampaignUpdate,
    db: DbSession,
):
    campaign = await _lock_campaign(db, campaign_id)

    if campaign.is_active:
        raise HTTPException(409, "Deactivate the campaign before editing it")

    transaction_exists = await db.scalar(
        select(RewardTransaction.id)
        .where(RewardTransaction.campaign_id == campaign.id)
        .limit(1)
    )
    if transaction_exists is not None:
        raise HTTPException(
            409,
            "Campaign settings cannot be changed after budget transactions exist",
        )

    data = payload.model_dump(exclude_unset=True)
    if not data:
        return campaign

    if data.get("currency") is not None:
        data["currency"] = data["currency"].upper()

    current_service_ids = [s.id for s in campaign.eligible_services]
    merged = {
        field: getattr(campaign, field)
        for field in RewardCampaignCreate.model_fields
        if field != "eligible_service_ids"
    }
    merged["eligible_service_ids"] = current_service_ids
    merged.update(data)
    if "eligible_service_ids" in payload.model_fields_set:
        merged["eligible_service_ids"] = payload.eligible_service_ids or []

    try:
        validated = RewardCampaignCreate.model_validate(merged)
    except Exception as exc:
        raise HTTPException(422, str(exc)) from exc

    for field, value in validated.model_dump(exclude={"eligible_service_ids"}).items():
        setattr(campaign, field, value)

    if "eligible_service_ids" in payload.model_fields_set:
        campaign.eligible_services = await _resolve_eligible_services(
            db, validated.campaign_type, validated.eligible_service_ids
        )

    await db.commit()
    await db.refresh(campaign)
    return campaign


@router.post("/{campaign_id}/activate", response_model=RewardCampaignOut)
async def activate_campaign(
    campaign_id: uuid.UUID,
    db: DbSession,
    admin: CurrentAdmin,
):
    campaign = await _lock_campaign(db, campaign_id)
    now = datetime.now(UTC)

    if campaign.ends_at is not None and campaign.ends_at <= now:
        raise HTTPException(409, "An ended campaign cannot be activated")

    if campaign.is_active:
        return campaign

    if campaign.campaign_type == CampaignType.LUCKY_DRAW:
        if campaign.max_winners is None or campaign.max_winners < 1:
            raise HTTPException(409, "Lucky draw requires a valid winner limit")

        prize_reserve = (
            Decimal(campaign.max_winners) * campaign.reward_cost
        ).quantize(Decimal("0.01"))

        await reserve_budget(
            db,
            campaign.id,
            prize_reserve,
            created_by=admin.id,
            idempotency_key=f"campaign:{campaign.id}:lucky-draw-prizes",
            note="Reserve maximum lucky-draw prize budget",
        )

    campaign.is_active = True
    await db.commit()
    await db.refresh(campaign)
    return campaign


@router.post("/{campaign_id}/deactivate", response_model=RewardCampaignOut)
async def deactivate_campaign(campaign_id: uuid.UUID, db: DbSession):
    campaign = await _lock_campaign(db, campaign_id)
    campaign.is_active = False
    await db.commit()
    await db.refresh(campaign)
    return campaign
