import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import Product
from app.models.customer import Customer
from app.models.reward_notification import RewardCustomerNotificationOutbox
from app.models.rewards import (
    CampaignType,
    RewardClaim,
    RewardClaimStatus,
    RewardType,
)
from app.models.wallet import WalletTransactionType
from app.services.public_activity import enqueue_public_activity
from app.services.reward_claims import create_reward_delivery
from app.services.rewards import _lock_campaign, reserve_budget, spend_budget
from app.services.wallet import get_or_create_wallet_account, post_wallet_transaction


async def assign_personal_gift(
    db: AsyncSession,
    *,
    campaign_id: uuid.UUID,
    customer_id: uuid.UUID,
    admin_id: uuid.UUID,
    now: datetime | None = None,
) -> RewardClaim:
    """Assign one personal gift within the caller's transaction."""
    now = now or datetime.now(UTC)
    campaign = await _lock_campaign(db, campaign_id)

    if campaign.campaign_type != CampaignType.PERSONAL_GIFT:
        raise HTTPException(409, "Only personal-gift campaigns can be assigned.")

    if not campaign.is_active:
        raise HTTPException(409, "This personal-gift campaign is not active.")

    starts_at = campaign.starts_at
    ends_at = campaign.ends_at
    if starts_at.tzinfo is None:
        starts_at = starts_at.replace(tzinfo=UTC)
    if ends_at is not None and ends_at.tzinfo is None:
        ends_at = ends_at.replace(tzinfo=UTC)

    if starts_at > now:
        raise HTTPException(409, "This personal-gift campaign has not started.")
    if ends_at is not None and ends_at <= now:
        raise HTTPException(409, "This personal-gift campaign has ended.")

    customer = await db.scalar(
        select(Customer)
        .where(Customer.id == customer_id)
        .with_for_update()
    )
    if customer is None:
        raise HTTPException(404, "Customer not found.")
    if customer.is_blocked:
        raise HTTPException(409, "Rewards cannot be assigned to a blocked customer.")

    existing_claim = await db.scalar(
        select(RewardClaim).where(
            RewardClaim.campaign_id == campaign.id,
            RewardClaim.customer_id == customer_id,
        )
    )
    if existing_claim is not None:
        raise HTTPException(409, "This customer has already been assigned this gift.")

    if campaign.max_claims is not None:
        assigned_count = await db.scalar(
            select(func.count(RewardClaim.id)).where(
                RewardClaim.campaign_id == campaign.id
            )
        )
        if assigned_count >= campaign.max_claims:
            raise HTTPException(409, "The campaign has reached its assignment limit.")

    product = None
    if campaign.reward_type == RewardType.STORE_CREDIT:
        if campaign.reward_value <= 0:
            raise HTTPException(409, "Store-credit rewards must have a positive value.")
    elif campaign.reward_type == RewardType.FREE_ADDON:
        if campaign.reward_product_id is None:
            raise HTTPException(409, "This gift campaign has no catalog reward product.")

        product = await db.scalar(
            select(Product)
            .where(
                Product.id == campaign.reward_product_id,
                Product.is_active.is_(True),
            )
            .with_for_update()
        )
        if product is None:
            raise HTTPException(409, "The reward product is missing or inactive.")
    else:
        raise HTTPException(409, "Unsupported personal-gift reward type.")

    available_budget = (
        campaign.budget_limit
        - campaign.reserved_budget
        - campaign.spent_budget
    )
    if campaign.reward_cost > available_budget:
        raise HTTPException(409, "The campaign has insufficient reward budget.")

    claim = RewardClaim(
        campaign_id=campaign.id,
        customer_id=customer_id,
        order_id=None,
        code_hash=None,
        status=RewardClaimStatus.AWARDED,
        reserved_cost=campaign.reward_cost,
        actual_cost=campaign.reward_cost,
        claimed_at=now,
        expires_at=campaign.ends_at,
    )
    db.add(claim)
    await db.flush()

    await reserve_budget(
        db,
        campaign.id,
        campaign.reward_cost,
        claim_id=claim.id,
        customer_id=customer_id,
        created_by=admin_id,
        idempotency_key=f"personal-gift:{claim.id}:reserve",
        note="Personal-gift assignment reservation",
    )
    await spend_budget(
        db,
        campaign.id,
        campaign.reward_cost,
        claim_id=claim.id,
        customer_id=customer_id,
        created_by=admin_id,
        idempotency_key=f"personal-gift:{claim.id}:spend",
        note="Personal-gift assignment",
    )

    if campaign.reward_type == RewardType.STORE_CREDIT:
        wallet = await get_or_create_wallet_account(
            db, customer_id, campaign.currency
        )
        await post_wallet_transaction(
            db,
            wallet_account_id=wallet.id,
            transaction_type=WalletTransactionType.CREDIT,
            amount=campaign.reward_value,
            idempotency_key=f"reward-claim:{claim.id}:wallet-credit",
            source_type="campaign_reward",
            source_id=claim.id,
            note=f"Personal gift from campaign: {campaign.name}",
        )
        claim.status = RewardClaimStatus.FULFILLED
        claim.fulfilled_by = admin_id
        claim.fulfilled_at = now
    else:
        await create_reward_delivery(db, campaign, claim, admin_id=admin_id)

    if customer.telegram_id is not None:
        db.add(
            RewardCustomerNotificationOutbox(
                claim_id=claim.id,
                event_type="personal_gift_assigned",
                recipient_telegram_id=customer.telegram_id,
                payload={
                    "campaign_name": campaign.name,
                    "reward_type": campaign.reward_type.value,
                    "reward_value": str(campaign.reward_value),
                    "currency": campaign.currency,
                    "product_name": (
                        product.name
                        if campaign.reward_type == RewardType.FREE_ADDON
                        else None
                    ),
                },
            )
        )

    await enqueue_public_activity(
        db,
        f"personal_gift_assigned:{claim.id}",
        "personal_gift_assigned",
        campaign_name=campaign.name,
        customer_name=customer.full_name,
        reward_type=campaign.reward_type.value,
        product_name=product.name if product is not None else None,
        amount=(
            campaign.reward_value
            if campaign.reward_type == RewardType.STORE_CREDIT
            else claim.actual_cost
        ),
        currency=campaign.currency,
    )

    await db.flush()
    return claim
