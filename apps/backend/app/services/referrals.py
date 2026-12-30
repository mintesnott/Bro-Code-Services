import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Customer,
    Order,
    OrderItem,
    Product,
    RewardCustomerNotificationOutbox,
    Service,
    ServiceTransaction,
)
from app.models.rewards import (
    CampaignType,
    Referral,
    ReferralStatus,
    RewardCampaign,
    RewardCampaignEventOutbox,
    RewardClaim,
    RewardClaimStatus,
    RewardType,
)
from app.models.wallet import WalletTransactionType
from app.schemas.service_transaction import ServiceTransactionCreate
from app.services.public_activity import enqueue_public_activity
from app.services.reward_claims import create_reward_delivery
from app.services.rewards import reserve_budget, spend_budget
from app.services.wallet import (
    get_or_create_wallet_account,
    post_wallet_transaction,
)

ALLOCATED_CLAIM_STATUSES = (
    RewardClaimStatus.RESERVED,
    RewardClaimStatus.APPROVED,
    RewardClaimStatus.AWARDED,
    RewardClaimStatus.REDEEMED,
    RewardClaimStatus.FULFILLED,
)

ACTIVE_REFERRAL_CLAIM_STATUSES = (
    RewardClaimStatus.RESERVED,
    RewardClaimStatus.LATE_RESERVED,
    RewardClaimStatus.APPROVED,
    RewardClaimStatus.AWARDED,
    RewardClaimStatus.REDEEMED,
    RewardClaimStatus.LATE_REDEEMED,
    RewardClaimStatus.FULFILLED,
)

ISSUED_REFERRAL_CLAIM_STATUSES = (
    RewardClaimStatus.AWARDED,
    RewardClaimStatus.REDEEMED,
    RewardClaimStatus.LATE_REDEEMED,
    RewardClaimStatus.FULFILLED,
)


async def has_issued_referral_reward(
    db: AsyncSession,
    campaign_id: uuid.UUID,
    referrer_id: uuid.UUID,
) -> bool:
    claim_id = await db.scalar(
        select(RewardClaim.id).where(
            RewardClaim.campaign_id == campaign_id,
            RewardClaim.customer_id == referrer_id,
            RewardClaim.status.in_(ISSUED_REFERRAL_CLAIM_STATUSES),
        )
    )
    return claim_id is not None


async def _deactivate_campaign_if_exhausted(
    db: AsyncSession,
    campaign: RewardCampaign,
) -> bool:
    """Deactivate a capped campaign and enqueue its admin event exactly once."""
    if campaign.max_winners is None:
        return False

    allocated_count = await db.scalar(
        select(func.count(RewardClaim.id)).where(
            RewardClaim.campaign_id == campaign.id,
            RewardClaim.status.in_(ALLOCATED_CLAIM_STATUSES),
        )
    )

    if allocated_count < campaign.max_winners:
        return False

    campaign.is_active = False

    existing_event = await db.scalar(
        select(RewardCampaignEventOutbox.id).where(
            RewardCampaignEventOutbox.campaign_id == campaign.id,
            RewardCampaignEventOutbox.event_type == "REWARDS_EXHAUSTED",
        )
    )
    if existing_event is None:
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


async def _issue_qualified_referral_reward(
    db: AsyncSession,
    campaign: RewardCampaign,
    referrer_id: uuid.UUID,
    now: datetime,
) -> int:
    """Award one referrer immediately when their referral threshold is reached."""

    qualified_count = await db.scalar(
        select(func.count(Referral.id)).where(
            Referral.campaign_id == campaign.id,
            Referral.referrer_customer_id == referrer_id,
            Referral.status.in_(
                (ReferralStatus.QUALIFIED, ReferralStatus.REWARDED)
            ),
        )
    )

    if qualified_count < campaign.referrals_required:
        return 0

    existing_claim = await db.scalar(
        select(RewardClaim.id).where(
            RewardClaim.campaign_id == campaign.id,
            RewardClaim.customer_id == referrer_id,
            RewardClaim.status.in_(ACTIVE_REFERRAL_CLAIM_STATUSES),
        )
    )
    if existing_claim is not None:
        return 0

    # Historical rejected/cancelled/expired claims do not consume reward slots.
    # Legacy reserved/approved claims still count as allocated to avoid
    # exceeding the cap while older claims are being resolved.
    allocated_count = await db.scalar(
        select(func.count(RewardClaim.id)).where(
            RewardClaim.campaign_id == campaign.id,
            RewardClaim.status.in_(ALLOCATED_CLAIM_STATUSES),
        )
    )
    if campaign.max_winners is None:
        return 0
    if allocated_count >= campaign.max_winners:
        await _deactivate_campaign_if_exhausted(db, campaign)
        return 0

    if campaign.reward_type not in (
        RewardType.STORE_CREDIT,
        RewardType.FREE_ADDON,
    ):
        return 0

    reward_cost = campaign.reward_cost
    available_budget = (
        campaign.budget_limit
        - campaign.reserved_budget
        - campaign.spent_budget
    )
    if reward_cost > available_budget:
        return 0

    claim = RewardClaim(
        campaign_id=campaign.id,
        customer_id=referrer_id,
        code_hash=None,
        status=RewardClaimStatus.AWARDED,
        reserved_cost=reward_cost,
        actual_cost=reward_cost,
        claimed_at=now,
        expires_at=campaign.ends_at,
    )
    db.add(claim)
    await db.flush()

    await reserve_budget(
        db,
        campaign.id,
        reward_cost,
        claim_id=claim.id,
        customer_id=referrer_id,
        idempotency_key=f"referral-claim:{claim.id}:reserve",
        note="First-come-first-served referral reward allocation",
    )
    await spend_budget(
        db,
        campaign.id,
        reward_cost,
        claim_id=claim.id,
        customer_id=referrer_id,
        idempotency_key=f"referral-claim:{claim.id}:spend",
        note="Referral reward allocated",
    )

    if campaign.reward_type == RewardType.STORE_CREDIT:
        wallet = await get_or_create_wallet_account(
            db, referrer_id, campaign.currency
        )
        await post_wallet_transaction(
            db,
            wallet_account_id=wallet.id,
            transaction_type=WalletTransactionType.CREDIT,
            amount=campaign.reward_value,
            idempotency_key=f"reward-claim:{claim.id}:wallet-credit",
            source_type="campaign_reward",
            source_id=claim.id,
            note=f"Referral reward for campaign: {campaign.name}",
        )
        claim.status = RewardClaimStatus.FULFILLED
        claim.fulfilled_at = now
        await db.execute(
            update(Referral)
            .where(
                Referral.campaign_id == campaign.id,
                Referral.referrer_customer_id == referrer_id,
                Referral.status == ReferralStatus.QUALIFIED,
            )
            .values(status=ReferralStatus.REWARDED)
        )
    else:
        delivery = await create_reward_delivery(db, campaign, claim)

    referrer = await db.get(Customer, referrer_id)
    if referrer is not None and referrer.telegram_id is not None:
        db.add(
            RewardCustomerNotificationOutbox(
                claim_id=claim.id,
                event_type="referral_reward_issued",
                recipient_telegram_id=referrer.telegram_id,
                payload={
                    "campaign_name": campaign.name,
                    "reward_type": campaign.reward_type.value,
                    "reward_value": str(campaign.reward_value),
                    "currency": campaign.currency,
                    "delivery_pending": (
                        campaign.reward_type != RewardType.STORE_CREDIT
                    ),
                },
            )
        )

    await enqueue_public_activity(
        db,
        f"referral_reward_awarded:{claim.id}",
        "referral_reward_awarded",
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

    # The claim is now allocated. Deactivate immediately if this used
    # the final reward slot; the scheduled end date remains unchanged.
    await _deactivate_campaign_if_exhausted(db, campaign)
    return 1


async def record_service_transaction(
    db: AsyncSession,
    payload: ServiceTransactionCreate,
    admin_id: uuid.UUID,
) -> tuple[ServiceTransaction, int, int]:
    """Record service evidence without qualifying product referral campaigns.

    Referral qualification is exclusively driven by completed product orders.
    The two zero values preserve the existing route response contract.
    The caller owns the database commit.
    """
    customer = await db.get(Customer, payload.customer_id)
    if customer is None:
        raise HTTPException(404, "Customer not found.")

    service = await db.get(Service, payload.service_id)
    if service is None or not service.is_active:
        raise HTTPException(404, "Active service not found.")

    if payload.reference:
        existing = await db.scalar(
            select(ServiceTransaction.id).where(
                ServiceTransaction.reference == payload.reference
            )
        )
        if existing is not None:
            raise HTTPException(
                409,
                "A service transaction with this reference already exists.",
            )

    transaction = ServiceTransaction(
        customer_id=customer.id,
        service_id=service.id,
        created_by=admin_id,
        amount=payload.amount,
        currency=payload.currency,
        reference=payload.reference,
        note=payload.note,
    )
    db.add(transaction)
    await db.flush()
    await enqueue_public_activity(
        db,
        f"service_completed:{transaction.id}",
        "service_completed",
        service_name=service.name,
        amount=transaction.amount,
        currency=transaction.currency,
    )

    return transaction, 0, 0


async def qualify_referrals_for_completed_order(
    db: AsyncSession,
    order: Order,
) -> tuple[int, int]:
    """Qualify product referrals and retry reward issuance after completion.

    The caller must invoke this only on a transition into COMPLETED and owns
    the transaction commit. Qualification and claim issuance are idempotent
    under the campaign row lock.
    """
    from app.models.order import OrderStatus

    if order.status != OrderStatus.COMPLETED or order.completed_at is None:
        return 0, 0

    customer = await db.get(Customer, order.customer_id)
    if customer is None or customer.is_blocked:
        return 0, 0

    purchased_product_ids = set(
        (
            await db.scalars(
                select(Product.id)
                .join(OrderItem, OrderItem.product_id == Product.id)
                .where(
                    OrderItem.order_id == order.id,
                    OrderItem.product_id.is_not(None),
                    Product.is_active.is_(True),
                )
            )
        ).all()
    )

    completed_at = order.completed_at
    now = datetime.now(UTC)
    qualified_count = 0
    rewards_issued = 0

    campaigns = (
        await db.scalars(
            select(RewardCampaign)
            .where(
                RewardCampaign.campaign_type == CampaignType.REFERRAL,
                RewardCampaign.is_active.is_(True),
                RewardCampaign.starts_at <= completed_at,
            )
            .order_by(RewardCampaign.id)
        )
    ).all()

    for campaign_candidate in campaigns:
        campaign = await db.scalar(
            select(RewardCampaign)
            .where(RewardCampaign.id == campaign_candidate.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if campaign is None or not campaign.is_active:
            continue
        if campaign.starts_at > completed_at:
            continue
        if (
            campaign.ends_at is not None
            and campaign.ends_at <= completed_at
        ):
            continue

        if (
            customer.is_blocked is False
            and order.currency == campaign.currency
            and (
                campaign.minimum_qualifying_order_amount is None
                or order.total_amount >= campaign.minimum_qualifying_order_amount
            )
            and purchased_product_ids.intersection(campaign.eligible_product_ids)
        ):
            referral = await db.scalar(
                select(Referral)
                .where(
                    Referral.campaign_id == campaign.id,
                    Referral.referred_customer_id == customer.id,
                    Referral.status == ReferralStatus.PENDING,
                )
                .with_for_update()
            )

            if referral is not None:
                # qualifying_order_id is globally unique in the existing
                # schema. Avoid assigning an order already used elsewhere.
                already_used = await db.scalar(
                    select(Referral.id).where(
                        Referral.qualifying_order_id == order.id
                    )
                )
                if already_used is None:
                    referral.status = ReferralStatus.QUALIFIED
                    referral.qualified_at = completed_at
                    referral.qualifying_order_id = order.id
                    qualified_count += 1

        # Retry allocation independently of whether this order qualified
        # a new referral. This allows previously qualified referrals to
        # receive their reward when campaign budget becomes available.
        qualified_referrers = (
            await db.scalars(
                select(Referral.referrer_customer_id)
                .where(
                    Referral.campaign_id == campaign.id,
                    Referral.status == ReferralStatus.QUALIFIED,
                )
                .group_by(Referral.referrer_customer_id)
                .order_by(
                    func.min(Referral.qualified_at),
                    Referral.referrer_customer_id,
                )
            )
        ).all()

        for referrer_id in qualified_referrers:
            rewards_issued += await _issue_qualified_referral_reward(
                db,
                campaign,
                referrer_id,
                now,
            )
            if not campaign.is_active:
                break

    return qualified_count, rewards_issued
