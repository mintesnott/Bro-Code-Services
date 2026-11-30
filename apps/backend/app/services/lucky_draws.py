import secrets
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardCampaignDraw,
    RewardCampaignDrawWinner,
    RewardClaim,
    RewardClaimStatus,
    RewardTransaction,
    RewardTransactionType,
    RewardType,
)
from app.services.reward_claims import create_reward_delivery
from app.services.rewards import release_budget, spend_budget


async def execute_lucky_draw(
    db: AsyncSession,
    campaign_id: uuid.UUID,
    admin_id: uuid.UUID,
) -> tuple[RewardCampaignDraw, uuid.UUID | None]:
    """Execute and permanently record a lucky draw exactly once."""
    campaign = await db.scalar(
        select(RewardCampaign)
        .where(RewardCampaign.id == campaign_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if campaign is None:
        raise HTTPException(404, "Campaign not found")

    if campaign.campaign_type != CampaignType.LUCKY_DRAW:
        raise HTTPException(409, "This campaign is not a lucky draw")

    existing_draw = await db.scalar(
        select(RewardCampaignDraw).where(
            RewardCampaignDraw.campaign_id == campaign.id
        )
    )
    if existing_draw is not None:
        raise HTTPException(409, "This lucky draw has already been executed")

    now = datetime.now(UTC)
    if campaign.ends_at is None or campaign.ends_at > now:
        raise HTTPException(409, "The lucky draw has not ended")

    activation_reservation = await db.scalar(
        select(RewardTransaction.id).where(
            RewardTransaction.campaign_id == campaign.id,
            RewardTransaction.transaction_type == RewardTransactionType.RESERVE,
            RewardTransaction.idempotency_key
            == f"campaign:{campaign.id}:lucky-draw-prizes",
        )
    )
    if activation_reservation is None:
        raise HTTPException(409, "The lucky draw was never activated")

    if (
        campaign.reward_type != RewardType.DRAW_ENTRY
        or campaign.max_winners != 1
        or campaign.reward_quantity != 1
        or campaign.reward_product_id is None
    ):
        raise HTTPException(409, "The lucky draw configuration is invalid")

    entries = list((await db.scalars(
        select(RewardClaim)
        .where(
            RewardClaim.campaign_id == campaign.id,
            RewardClaim.status == RewardClaimStatus.RESERVED,
        )
        .order_by(RewardClaim.claimed_at.asc(), RewardClaim.id.asc())
        .with_for_update()
    )).all())

    if entries:
        from app.models.catalog import Product

        product = await db.scalar(
            select(Product).where(
                Product.id == campaign.reward_product_id,
                Product.is_active.is_(True),
            )
        )
        if product is None or product.available_quantity < 1:
            raise HTTPException(409, "The lucky-draw prize product is unavailable")

    draw = RewardCampaignDraw(
        campaign_id=campaign.id,
        executed_by=admin_id,
        executed_at=now,
        eligible_entries_count=len(entries),
        winner_count=1 if entries else 0,
        selection_method="secure_random_v1",
    )
    db.add(draw)
    await db.flush()

    campaign.is_active = False
    winner_claim_id = None

    if entries:
        winner = secrets.choice(entries)
        winner.status = RewardClaimStatus.AWARDED
        winner.approved_by = admin_id
        winner.approved_at = now
        winner_claim_id = winner.id

        db.add(
            RewardCampaignDrawWinner(
                draw_id=draw.id,
                claim_id=winner.id,
                position=1,
            )
        )
        await create_reward_delivery(db, campaign, winner, admin_id)

        await spend_budget(
            db,
            campaign.id,
            campaign.reward_cost,
            claim_id=winner.id,
            customer_id=winner.customer_id,
            created_by=admin_id,
            idempotency_key=f"campaign:{campaign.id}:lucky-draw-prize:spend",
            note="Lucky-draw winning prize",
        )

        for entry in entries:
            if entry.id != winner.id:
                entry.status = RewardClaimStatus.EXPIRED
    else:
        if campaign.reward_cost > 0:
            await release_budget(
                db,
                campaign.id,
                campaign.reward_cost,
                created_by=admin_id,
                idempotency_key=f"campaign:{campaign.id}:lucky-draw-prize:release",
                note="Release prize budget because the draw had no entries",
            )

    await db.flush()
    return draw, winner_claim_id
