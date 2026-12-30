import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.customer import Customer
from app.models.order import Order, OrderStatus
from app.models.reward_notification import RewardCustomerNotificationOutbox
from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardCampaignEventOutbox,
    RewardClaim,
    RewardClaimStatus,
    RewardType,
)
from app.models.wallet import WalletTransactionType
from app.services.public_activity import enqueue_public_activity
from app.services.reward_claims import create_reward_delivery
from app.services.rewards import _lock_campaign, reserve_budget, spend_budget
from app.services.wallet import get_or_create_wallet_account, post_wallet_transaction

ALLOCATED_CLAIM_STATUSES = (
    RewardClaimStatus.RESERVED,
    RewardClaimStatus.LATE_RESERVED,
    RewardClaimStatus.APPROVED,
    RewardClaimStatus.AWARDED,
    RewardClaimStatus.REDEEMED,
    RewardClaimStatus.LATE_REDEEMED,
    RewardClaimStatus.FULFILLED,
)


async def _deactivate_if_exhausted(
    db: AsyncSession,
    campaign: RewardCampaign,
) -> bool:
    """Deactivate an exhausted campaign and enqueue its event exactly once."""
    if campaign.max_winners is None:
        raise HTTPException(409, "The campaign has no winner limit.")

    allocated_count = await db.scalar(
        select(func.count(RewardClaim.id)).where(
            RewardClaim.campaign_id == campaign.id,
            RewardClaim.status.in_(ALLOCATED_CLAIM_STATUSES),
        )
    )

    if allocated_count < campaign.max_winners:
        return False

    campaign.is_active = False

    event_exists = await db.scalar(
        select(RewardCampaignEventOutbox.id).where(
            RewardCampaignEventOutbox.campaign_id == campaign.id,
            RewardCampaignEventOutbox.event_type == "REWARDS_EXHAUSTED",
        )
    )
    if event_exists is None:
        db.add(
            RewardCampaignEventOutbox(
                campaign_id=campaign.id,
                event_type="REWARDS_EXHAUSTED",
                status="pending",
                attempts=0,
            )
        )

    await db.flush()
    return True


async def allocate_automatic_reward(
    db: AsyncSession,
    *,
    campaign_id: uuid.UUID,
    customer_id: uuid.UUID,
    order_id: uuid.UUID,
    now: datetime | None = None,
) -> RewardClaim:
    """Allocate one milestone reward atomically within the caller's transaction.

    The caller owns commit/rollback. Repeating the same campaign/customer/order
    request returns the existing awarded claim without repeating ledger entries.
    """
    now = now or datetime.now(UTC)
    campaign = await _lock_campaign(db, campaign_id)

    if campaign.campaign_type != CampaignType.MILESTONE:
        raise HTTPException(
            409,
            "Automatic allocation is only supported for milestone campaigns.",
        )

    existing_claim = await db.scalar(
        select(RewardClaim).where(
            RewardClaim.campaign_id == campaign.id,
            RewardClaim.customer_id == customer_id,
        )
    )
    if existing_claim is not None:
        if (
            existing_claim.order_id == order_id
            and existing_claim.status
            in (RewardClaimStatus.AWARDED, RewardClaimStatus.FULFILLED)
        ):
            return existing_claim
        raise HTTPException(
            409,
            "This customer already has a claim for this campaign.",
        )

    order = await db.scalar(
        select(Order).where(
            Order.id == order_id,
            Order.customer_id == customer_id,
        )
    )
    if order is None:
        raise HTTPException(404, "Qualifying order not found for this customer.")
    if order.status != OrderStatus.COMPLETED or order.completed_at is None:
        raise HTTPException(
            409,
            "Only completed orders with a recorded completion time can qualify.",
        )

    completed_at = order.completed_at
    if completed_at.tzinfo is None:
        completed_at = completed_at.replace(tzinfo=UTC)

    if completed_at < campaign.starts_at:
        raise HTTPException(409, "The order was completed before this campaign started.")
    if campaign.ends_at is not None and completed_at >= campaign.ends_at:
        raise HTTPException(409, "The order was completed after this campaign ended.")

    existing_order_claim = await db.scalar(
        select(RewardClaim).where(RewardClaim.order_id == order_id)
    )
    if existing_order_claim is not None:
        raise HTTPException(409, "This order has already been used for a reward.")

    if not campaign.is_active:
        raise HTTPException(409, "This campaign is not active.")
    if campaign.max_winners is None:
        raise HTTPException(409, "The campaign has no winner limit.")

    if campaign.reward_type not in (
        RewardType.STORE_CREDIT,
        RewardType.FREE_ADDON,
    ):
        raise HTTPException(409, "Unsupported automatic reward type.")

    if (
        campaign.reward_type == RewardType.STORE_CREDIT
        and campaign.reward_value <= 0
    ):
        raise HTTPException(409, "Store-credit rewards must have a positive value.")

    allocated_count = await db.scalar(
        select(func.count(RewardClaim.id)).where(
            RewardClaim.campaign_id == campaign.id,
            RewardClaim.status.in_(ALLOCATED_CLAIM_STATUSES),
        )
    )
    if allocated_count >= campaign.max_winners:
        await _deactivate_if_exhausted(db, campaign)
        raise HTTPException(409, "All campaign rewards have been allocated.")

    reward_cost = campaign.reward_cost
    available_budget = (
        campaign.budget_limit
        - campaign.reserved_budget
        - campaign.spent_budget
    )
    if reward_cost > available_budget:
        raise HTTPException(409, "The campaign has insufficient reward budget.")

    claim = RewardClaim(
        campaign_id=campaign.id,
        customer_id=customer_id,
        order_id=order_id,
        code_hash=None,
        status=RewardClaimStatus.AWARDED,
        reserved_cost=reward_cost,
        actual_cost=reward_cost,
        claimed_at=now,
        expires_at=campaign.ends_at,
    )
    db.add(claim)
    await db.flush()

    if reward_cost > 0:
        await reserve_budget(
            db,
            campaign.id,
            reward_cost,
            claim_id=claim.id,
            customer_id=customer_id,
            order_id=order_id,
            idempotency_key=f"automatic-reward:{claim.id}:reserve",
            note="Automatic milestone reward reservation",
        )
        await spend_budget(
            db,
            campaign.id,
            reward_cost,
            claim_id=claim.id,
            customer_id=customer_id,
            order_id=order_id,
            idempotency_key=f"automatic-reward:{claim.id}:spend",
            note="Automatic milestone reward allocation",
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
            note=f"Milestone reward for campaign: {campaign.name}",
        )
        claim.status = RewardClaimStatus.FULFILLED
        claim.fulfilled_at = now
    else:
        delivery = await create_reward_delivery(db, campaign, claim)

    customer = await db.get(Customer, customer_id)
    if customer is not None and customer.telegram_id is not None:
        db.add(
            RewardCustomerNotificationOutbox(
                claim_id=claim.id,
                event_type="milestone_reward_issued",
                recipient_telegram_id=customer.telegram_id,
                payload={
                    "campaign_name": campaign.name,
                    "reward_type": campaign.reward_type.value,
                    "reward_value": str(campaign.reward_value),
                    "currency": campaign.currency,
                    "product_name": (
                        delivery.product_name_snapshot
                        if campaign.reward_type == RewardType.FREE_ADDON
                        else None
                    ),
                    "delivery_pending": (
                        campaign.reward_type == RewardType.FREE_ADDON
                    ),
                },
            )
        )

    await enqueue_public_activity(
        db,
        f"milestone_reward_awarded:{claim.id}",
        "milestone_reward_awarded",
        campaign_name=campaign.name,
        reward_type=campaign.reward_type.value,
        product_name=(
            delivery.product_name_snapshot
            if campaign.reward_type == RewardType.FREE_ADDON
            else None
        ),
        amount=(
            campaign.reward_value
            if campaign.reward_type == RewardType.STORE_CREDIT
            else claim.actual_cost
        ),
        currency=campaign.currency,
    )
    await _deactivate_if_exhausted(db, campaign)
    await db.flush()
    return claim
