import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import Permission
from app.models.catalog import Product
from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardTransaction,
    RewardType,
)
from app.schemas.rewards import (
    RewardCampaignCreate,
    RewardCampaignDrawOut,
    RewardCampaignOut,
    RewardCampaignUpdate,
)
from app.services.campaign_notifications import (
    cancel_pending_campaign_notifications,
    create_campaign_activation_notification,
)
from app.services.lucky_draws import execute_lucky_draw
from app.services.rewards import reserve_budget

router = APIRouter(
    prefix="/admin/campaigns",
    tags=["admin: campaigns"],
    dependencies=[Depends(require_permission(Permission.CAMPAIGNS_MANAGE))],
)


async def _resolve_eligible_products(
    db: DbSession,
    campaign_type: CampaignType,
    product_ids: list[uuid.UUID],
) -> list[Product]:
    if campaign_type not in (CampaignType.REFERRAL, CampaignType.DISCOUNT):
        if product_ids:
            raise HTTPException(
                422, "Only discount and referral campaigns can select eligible products"
            )
        return []

    if len(product_ids) != len(set(product_ids)):
        raise HTTPException(422, "Duplicate eligible product IDs are not allowed")

    if not product_ids:
        return []

    products = list((await db.scalars(
        select(Product).where(
            Product.id.in_(product_ids),
            Product.is_active.is_(True),
        )
    )).all())

    if len(products) != len(product_ids):
        raise HTTPException(
            422, "One or more selected products do not exist or are inactive"
        )

    if campaign_type == CampaignType.DISCOUNT and any(
        product.pricing_mode == "usdt" for product in products
    ):
        raise HTTPException(
            422, "USDT products cannot be selected for discount campaigns"
        )

    return products

async def _resolve_reward_product(
    db: DbSession,
    campaign_type: CampaignType,
    reward_type: RewardType,
    reward_product_id: uuid.UUID | None,
    reward_quantity: int = 1,
) -> Product | None:
    needs_product = reward_type == RewardType.FREE_ADDON or (
        campaign_type == CampaignType.LUCKY_DRAW
        and reward_type == RewardType.DRAW_ENTRY
    )

    if not needs_product:
        if reward_product_id is not None:
            raise HTTPException(422, "This reward type cannot select a product")
        return None

    if reward_product_id is None:
        raise HTTPException(422, "This reward requires a reward product")

    product = await db.scalar(
        select(Product)
        .where(
            Product.id == reward_product_id,
            Product.is_active.is_(True),
        )
        .with_for_update()
    )
    if product is None:
        raise HTTPException(422, "Reward product does not exist or is inactive")

    if product.pricing_mode == "usdt":
        raise HTTPException(
            422, "USDT products cannot be used as campaign reward products"
        )

    if campaign_type == CampaignType.LUCKY_DRAW:
        if reward_quantity != 1:
            raise HTTPException(422, "Lucky-draw prize quantity must be 1")
        if product.available_quantity < 1:
            raise HTTPException(409, "Lucky-draw prize product is out of stock")

    return product


def _calculate_reward_cost(payload: RewardCampaignCreate, product: Product | None) -> Decimal | None:
    cost: Decimal | None = None

    if payload.campaign_type == CampaignType.DISCOUNT:
        if payload.reward_type == RewardType.PERCENTAGE:
            cost = payload.max_discount_amount
        else:
            cost = payload.reward_value
    elif payload.reward_type == RewardType.STORE_CREDIT:
        cost = payload.reward_value
    elif payload.reward_type == RewardType.FREE_ADDON:
        if product is None or product.cost_price is None:
            raise HTTPException(
                422,
                "Set an acquisition cost for the selected reward product first",
            )
        cost = product.cost_price * payload.reward_quantity

    if cost is None:
        return None

    if payload.campaign_type == CampaignType.REFERRAL:
        total_budget = cost * (payload.max_winners or 0)
    else:
        total_budget = cost

    if total_budget > payload.budget_limit:
        raise HTTPException(
            422,
            "The calculated reward cost exceeds the campaign budget limit",
        )

    return cost.quantize(Decimal("0.01"))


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
    data = payload.model_dump(exclude={"eligible_product_ids"})
    data["currency"] = payload.currency.upper()
    eligible_products = await _resolve_eligible_products(
        db, payload.campaign_type, payload.eligible_product_ids
    )
    reward_product = await _resolve_reward_product(
        db,
        payload.campaign_type,
        payload.reward_type,
        payload.reward_product_id,
        payload.reward_quantity,
    )
    reward_cost = _calculate_reward_cost(payload, reward_product)
    if reward_cost is not None:
        data["reward_cost"] = reward_cost

    campaign = RewardCampaign(
        **data,
        created_by=admin.id,
        is_active=False,
    )
    campaign.eligible_products = eligible_products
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

    if campaign.reward_type == RewardType.PHYSICAL_GIFT:
        raise HTTPException(
            409,
            "Legacy physical_gift campaigns are read-only; create a free_addon campaign instead.",
        )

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

    current_product_ids = [product.id for product in campaign.eligible_products]
    merged = {
        field: getattr(campaign, field)
        for field in RewardCampaignCreate.model_fields
        if field != "eligible_product_ids"
    }
    merged["eligible_product_ids"] = current_product_ids
    merged.update(data)
    if "eligible_product_ids" in payload.model_fields_set:
        merged["eligible_product_ids"] = payload.eligible_product_ids or []

    try:
        validated = RewardCampaignCreate.model_validate(merged)
    except Exception as exc:
        raise HTTPException(422, str(exc)) from exc

    reward_product = await _resolve_reward_product(
        db,
        validated.campaign_type,
        validated.reward_type,
        validated.reward_product_id,
        validated.reward_quantity,
    )
    reward_cost = _calculate_reward_cost(validated, reward_product)

    for field, value in validated.model_dump(exclude={"eligible_product_ids"}).items():
        setattr(campaign, field, value)

    if reward_cost is not None:
        campaign.reward_cost = reward_cost

    if "eligible_product_ids" in payload.model_fields_set:
        campaign.eligible_products = await _resolve_eligible_products(
            db, validated.campaign_type, validated.eligible_product_ids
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

    if campaign.reward_type == RewardType.PHYSICAL_GIFT:
        raise HTTPException(
            409,
            "Legacy physical_gift campaigns cannot be activated; create a free_addon campaign instead.",
        )

    if campaign.is_active:
        return campaign

    if campaign.campaign_type == CampaignType.REFERRAL:
        eligible_products = list(campaign.eligible_products)
        if not eligible_products:
            raise HTTPException(
                409, "Referral campaigns require at least one eligible product"
            )
        if any(not product.is_active for product in eligible_products):
            raise HTTPException(
                409, "All eligible referral products must be active"
            )

    if (
        campaign.reward_type == RewardType.FREE_ADDON
        or campaign.campaign_type == CampaignType.LUCKY_DRAW
    ):
        await _resolve_reward_product(
            db,
            campaign.campaign_type,
            campaign.reward_type,
            campaign.reward_product_id,
            campaign.reward_quantity,
        )

    if (
        campaign.campaign_type == CampaignType.MILESTONE
        and (campaign.max_winners is None or campaign.max_winners < 1)
    ):
        raise HTTPException(409, "Milestone campaigns require a valid winner limit")

    if campaign.campaign_type == CampaignType.LUCKY_DRAW:
        if campaign.max_winners != 1:
            raise HTTPException(409, "Lucky draws must have exactly one winner")
        if campaign.ends_at is None:
            raise HTTPException(409, "Lucky draws require an end date")
        if campaign.reward_quantity != 1:
            raise HTTPException(409, "Lucky-draw prize quantity must be 1")

        prize_reserve = campaign.reward_cost.quantize(Decimal("0.01"))

        await reserve_budget(
            db,
            campaign.id,
            prize_reserve,
            created_by=admin.id,
            idempotency_key=f"campaign:{campaign.id}:lucky-draw-prizes",
            note="Reserve maximum lucky-draw prize budget",
        )

    campaign.is_active = True
    await create_campaign_activation_notification(db, campaign)
    await db.commit()
    await db.refresh(campaign)
    return campaign


@router.post(
    "/{campaign_id}/draw",
    response_model=RewardCampaignDrawOut,
)
async def draw_lucky_campaign_winner(
    campaign_id: uuid.UUID,
    db: DbSession,
    admin: CurrentAdmin,
):
    draw, winner_claim_id = await execute_lucky_draw(
        db,
        campaign_id,
        admin.id,
    )
    await db.commit()
    await db.refresh(draw)
    return RewardCampaignDrawOut(
        draw_id=draw.id,
        campaign_id=draw.campaign_id,
        eligible_entries_count=draw.eligible_entries_count,
        winner_count=draw.winner_count,
        selection_method=draw.selection_method,
        executed_at=draw.executed_at,
        winner_claim_id=winner_claim_id,
    )


@router.post("/{campaign_id}/deactivate", response_model=RewardCampaignOut)
async def deactivate_campaign(campaign_id: uuid.UUID, db: DbSession):
    campaign = await _lock_campaign(db, campaign_id)
    campaign.is_active = False
    await cancel_pending_campaign_notifications(db, campaign.id)
    await db.commit()
    await db.refresh(campaign)
    return campaign
