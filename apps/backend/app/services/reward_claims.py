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
    RewardType,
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


async def create_reward_delivery(
    db: AsyncSession,
    campaign: RewardCampaign,
    claim: RewardClaim,
    admin_id: uuid.UUID | None = None,
):
    """Create an idempotent manual-delivery task for a free digital add-on."""
    from app.models.catalog import Product
    from app.models.customer import Customer
    from app.models.rewards import RewardDelivery, RewardDeliveryOutbox

    if campaign.reward_type not in (
        RewardType.FREE_ADDON,
        RewardType.PHYSICAL_GIFT,
    ):
        raise HTTPException(
            409,
            "This campaign does not use manual product delivery.",
        )

    if claim.status != RewardClaimStatus.AWARDED:
        raise HTTPException(409, "Only awarded claims can enter delivery.")

    existing = await db.scalar(
        select(RewardDelivery).where(RewardDelivery.claim_id == claim.id)
    )
    if existing is not None:
        return existing

    if campaign.reward_product_id is None:
        raise HTTPException(409, "The campaign has no reward product.")

    product = await db.scalar(
        select(Product).where(Product.id == campaign.reward_product_id)
    )
    if product is None:
        raise HTTPException(409, "The reward product no longer exists.")

    customer = await db.scalar(
        select(Customer).where(Customer.id == claim.customer_id)
    )
    if customer is None:
        raise HTTPException(404, "Reward customer not found.")

    delivery = RewardDelivery(
        claim_id=claim.id,
        product_id=product.id,
        product_name_snapshot=product.name,
        product_details_snapshot=product.details or {},
        product_input_fields_snapshot=product.input_fields or [],
        quantity=campaign.reward_quantity,
        customer_snapshot={
            "customer_id": str(customer.id),
            "full_name": customer.full_name,
            "telegram_id": customer.telegram_id,
            "telegram_username": customer.telegram_username,
            "phone": customer.phone,
            "email": customer.email,
        },
        status="pending",
        created_by=admin_id,
    )
    db.add(delivery)
    await db.flush()

    db.add(
        RewardDeliveryOutbox(
            claim_id=claim.id,
            status="pending",
            attempts=0,
        )
    )
    await db.flush()
    return delivery


async def confirm_reward_delivery(
    db: AsyncSession,
    claim_id: uuid.UUID,
    admin_id: uuid.UUID,
    delivery_reference: str | None = None,
    delivery_notes: str | None = None,
) -> RewardClaim:
    """Confirm actual manual delivery; never infer fulfillment from notification."""
    from app.models.rewards import RewardDelivery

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
    claim = await db.scalar(
        select(RewardClaim)
        .where(RewardClaim.id == claim_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if campaign is None or claim is None:
        raise HTTPException(404, "Reward claim not found.")

    if campaign.reward_type not in (
        RewardType.FREE_ADDON,
        RewardType.PHYSICAL_GIFT,
    ):
        raise HTTPException(
            409,
            "This claim does not use manual product delivery.",
        )

    delivery = await db.scalar(
        select(RewardDelivery)
        .where(RewardDelivery.claim_id == claim.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if delivery is None:
        raise HTTPException(404, "Reward delivery task not found.")

    if delivery.status == "delivered" and claim.status == RewardClaimStatus.FULFILLED:
        return claim

    if delivery.status != "pending" or claim.status != RewardClaimStatus.AWARDED:
        raise HTTPException(409, "This reward is not awaiting delivery.")

    now = datetime.now(UTC)
    delivery.status = "delivered"
    delivery.delivery_reference = delivery_reference
    delivery.delivery_notes = delivery_notes

    claim.status = RewardClaimStatus.FULFILLED
    claim.fulfilled_by = admin_id
    claim.fulfilled_at = now



    return claim
