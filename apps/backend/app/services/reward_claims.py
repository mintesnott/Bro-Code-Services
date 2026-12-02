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


async def create_reward_delivery(
    db: AsyncSession,
    campaign: RewardCampaign,
    claim: RewardClaim,
    admin_id: uuid.UUID | None = None,
):
    """Create an idempotent manual-delivery task for a gift or digital add-on."""
    from app.models.catalog import Product
    from app.models.customer import Customer
    from app.models.rewards import RewardDelivery, RewardDeliveryOutbox

    if campaign.reward_type not in (
        RewardType.FREE_ADDON,
        RewardType.PHYSICAL_GIFT,
        RewardType.DRAW_ENTRY,
    ) or (
        campaign.reward_type == RewardType.DRAW_ENTRY
        and campaign.campaign_type != CampaignType.LUCKY_DRAW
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
    delivery_details: dict[str, str] | None = None,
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
        RewardType.DRAW_ENTRY,
    ) or (
        campaign.reward_type == RewardType.DRAW_ENTRY
        and campaign.campaign_type != CampaignType.LUCKY_DRAW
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

    supplied_details = delivery_details or {}
    allowed_keys = {
        field["key"]
        for field in delivery.product_input_fields_snapshot
        if isinstance(field, dict) and isinstance(field.get("key"), str)
    }
    unknown_keys = set(supplied_details) - allowed_keys
    if unknown_keys:
        raise HTTPException(
            422,
            f"Unknown delivery detail field(s): {', '.join(sorted(unknown_keys))}.",
        )

    normalized_details: dict[str, str] = {}
    for field in delivery.product_input_fields_snapshot:
        if not isinstance(field, dict) or not isinstance(field.get("key"), str):
            continue

        key = field["key"]
        value = supplied_details.get(key, "").strip()
        if field.get("required", True) and not value:
            label = field.get("label") or key
            raise HTTPException(422, f"'{label}' is required to complete delivery.")
        if value:
            normalized_details[key] = value

    now = datetime.now(UTC)
    delivery.status = "delivered"
    delivery.delivery_reference = delivery_reference
    delivery.delivery_notes = delivery_notes
    delivery.delivery_details = normalized_details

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

    if campaign.campaign_type != CampaignType.LUCKY_DRAW:
        from app.models.customer import Customer
        from app.models.reward_notification import RewardCustomerNotificationOutbox

        recipient_telegram_id = await db.scalar(
            select(Customer.telegram_id).where(Customer.id == claim.customer_id)
        )
        if recipient_telegram_id is not None:
            db.add(
                RewardCustomerNotificationOutbox(
                    claim_id=claim.id,
                    event_type="reward_delivery_completed",
                    recipient_telegram_id=recipient_telegram_id,
                    payload={
                        "campaign_name": campaign.name,
                        "reward_type": campaign.reward_type.value,
                        "product_name": delivery.product_name_snapshot,
                    },
                )
            )

    await db.flush()
    return claim
