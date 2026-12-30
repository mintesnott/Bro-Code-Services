import hashlib
import secrets
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
    RewardTransaction,
    RewardTransactionType,
    RewardType,
)
from app.services.public_activity import enqueue_public_activity

CENT = Decimal("0.01")


def _validate_amount(amount: Decimal) -> Decimal:
    if not amount.is_finite() or amount < 0:
        raise HTTPException(422, "Reward amount must be a non-negative finite value.")

    if amount.quantize(CENT) != amount:
        raise HTTPException(422, "Reward amount cannot have more than two decimal places.")

    return amount


async def _lock_campaign(
    db: AsyncSession,
    campaign_id: uuid.UUID,
) -> RewardCampaign:
    campaign = await db.scalar(
        select(RewardCampaign)
        .where(RewardCampaign.id == campaign_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if campaign is None:
        raise HTTPException(404, "Reward campaign not found.")

    return campaign


async def _lock_idempotency_key(
    db: AsyncSession,
    idempotency_key: str | None,
) -> None:
    """Validate and serialize operations using the same idempotency key."""
    if idempotency_key is None:
        return

    if not idempotency_key.strip():
        raise HTTPException(422, "Idempotency key cannot be blank.")

    if len(idempotency_key) > 100:
        raise HTTPException(
            422,
            "Idempotency key cannot exceed 100 characters.",
        )

    await db.execute(
        text(
            "SELECT pg_advisory_xact_lock("
            "hashtextextended(:idempotency_key, 0)"
            ")"
        ),
        {"idempotency_key": idempotency_key},
    )


async def _existing_transaction(
    db: AsyncSession,
    *,
    idempotency_key: str | None,
    campaign_id: uuid.UUID,
    transaction_type: RewardTransactionType,
    amount: Decimal,
    claim_id: uuid.UUID | None,
    customer_id: uuid.UUID | None,
    order_id: uuid.UUID | None,
    currency: str,
) -> RewardTransaction | None:
    if not idempotency_key:
        return None

    existing = await db.scalar(
        select(RewardTransaction).where(
            RewardTransaction.idempotency_key == idempotency_key
        )
    )

    if existing is None:
        return None

    same_operation = (
        existing.campaign_id == campaign_id
        and existing.transaction_type == transaction_type
        and existing.amount == amount
        and existing.claim_id == claim_id
        and existing.customer_id == customer_id
        and existing.order_id == order_id
        and existing.currency == currency
    )

    if not same_operation:
        raise HTTPException(
            409,
            "Idempotency key has already been used for a different reward transaction.",
        )

    return existing


async def _record_transaction(
    db: AsyncSession,
    *,
    campaign: RewardCampaign,
    transaction_type: RewardTransactionType,
    amount: Decimal,
    claim_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    order_id: uuid.UUID | None = None,
    created_by: uuid.UUID | None = None,
    idempotency_key: str | None = None,
    note: str | None = None,
) -> RewardTransaction:
    transaction = RewardTransaction(
        campaign_id=campaign.id,
        claim_id=claim_id,
        customer_id=customer_id,
        order_id=order_id,
        created_by=created_by,
        transaction_type=transaction_type,
        amount=amount,
        currency=campaign.currency,
        idempotency_key=idempotency_key,
        note=note,
    )

    db.add(transaction)
    await db.flush()

    return transaction


async def reserve_budget(
    db: AsyncSession,
    campaign_id: uuid.UUID,
    amount: Decimal,
    *,
    claim_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    order_id: uuid.UUID | None = None,
    created_by: uuid.UUID | None = None,
    idempotency_key: str | None = None,
    note: str | None = None,
) -> RewardTransaction:
    """Reserve campaign budget for a reward commitment."""
    amount = _validate_amount(amount)
    await _lock_idempotency_key(db, idempotency_key)
    campaign = await _lock_campaign(db, campaign_id)

    existing = await _existing_transaction(
        db,
        idempotency_key=idempotency_key,
        campaign_id=campaign.id,
        transaction_type=RewardTransactionType.RESERVE,
        amount=amount,
        claim_id=claim_id,
        customer_id=customer_id,
        order_id=order_id,
        currency=campaign.currency,
    )
    if existing is not None:
        return existing

    committed = campaign.reserved_budget + campaign.spent_budget

    if committed + amount > campaign.budget_limit:
        raise HTTPException(409, "Campaign budget limit would be exceeded.")

    campaign.reserved_budget += amount

    return await _record_transaction(
        db,
        campaign=campaign,
        transaction_type=RewardTransactionType.RESERVE,
        amount=amount,
        claim_id=claim_id,
        customer_id=customer_id,
        order_id=order_id,
        created_by=created_by,
        idempotency_key=idempotency_key,
        note=note,
    )


async def release_budget(
    db: AsyncSession,
    campaign_id: uuid.UUID,
    amount: Decimal,
    *,
    claim_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    order_id: uuid.UUID | None = None,
    created_by: uuid.UUID | None = None,
    idempotency_key: str | None = None,
    note: str | None = None,
) -> RewardTransaction:
    """Release previously reserved campaign budget."""
    amount = _validate_amount(amount)
    await _lock_idempotency_key(db, idempotency_key)
    campaign = await _lock_campaign(db, campaign_id)

    existing = await _existing_transaction(
        db,
        idempotency_key=idempotency_key,
        campaign_id=campaign.id,
        transaction_type=RewardTransactionType.RELEASE,
        amount=amount,
        claim_id=claim_id,
        customer_id=customer_id,
        order_id=order_id,
        currency=campaign.currency,
    )
    if existing is not None:
        return existing

    if amount > campaign.reserved_budget:
        raise HTTPException(409, "Cannot release more than the reserved campaign budget.")

    campaign.reserved_budget -= amount

    return await _record_transaction(
        db,
        campaign=campaign,
        transaction_type=RewardTransactionType.RELEASE,
        amount=amount,
        claim_id=claim_id,
        customer_id=customer_id,
        order_id=order_id,
        created_by=created_by,
        idempotency_key=idempotency_key,
        note=note,
    )


async def spend_budget(
    db: AsyncSession,
    campaign_id: uuid.UUID,
    amount: Decimal,
    *,
    claim_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
    order_id: uuid.UUID | None = None,
    created_by: uuid.UUID | None = None,
    idempotency_key: str | None = None,
    note: str | None = None,
) -> RewardTransaction:
    """Convert previously reserved campaign budget into actual spending."""
    amount = _validate_amount(amount)
    await _lock_idempotency_key(db, idempotency_key)
    campaign = await _lock_campaign(db, campaign_id)

    existing = await _existing_transaction(
        db,
        idempotency_key=idempotency_key,
        campaign_id=campaign.id,
        transaction_type=RewardTransactionType.SPEND,
        amount=amount,
        claim_id=claim_id,
        customer_id=customer_id,
        order_id=order_id,
        currency=campaign.currency,
    )
    if existing is not None:
        return existing

    if amount > campaign.reserved_budget:
        raise HTTPException(409, "Cannot spend more than the reserved campaign budget.")

    campaign.reserved_budget -= amount
    campaign.spent_budget += amount

    return await _record_transaction(
        db,
        campaign=campaign,
        transaction_type=RewardTransactionType.SPEND,
        amount=amount,
        claim_id=claim_id,
        customer_id=customer_id,
        order_id=order_id,
        created_by=created_by,
        idempotency_key=idempotency_key,
        note=note,
    )



async def create_customer_claim(
    db: AsyncSession,
    campaign_id: uuid.UUID,
    customer_id: uuid.UUID,
) -> tuple[RewardClaim, str]:
    """Create a customer claim and return its one-time raw code.

    Only discount and lucky-draw campaigns are publicly claimable.
    Personal gifts are assigned by admins; referral and milestone
    rewards are issued by their qualification workflows.
    """
    campaign = await _lock_campaign(db, campaign_id)

    now = datetime.now(UTC)

    if not campaign.is_active:
        raise HTTPException(409, "This campaign is not active.")

    if campaign.starts_at > now:
        raise HTTPException(409, "This campaign has not started.")

    if campaign.ends_at is not None and campaign.ends_at <= now:
        raise HTTPException(409, "This campaign has ended.")

    if campaign.campaign_type not in (
        CampaignType.DISCOUNT,
        CampaignType.LUCKY_DRAW,
    ):
        raise HTTPException(
            409,
            "This reward is not directly claimable by customers.",
        )

    if campaign.campaign_type == CampaignType.LUCKY_DRAW:
        from app.models.catalog import Product

        if (
            campaign.reward_type != RewardType.DRAW_ENTRY
            or campaign.max_winners != 1
            or campaign.ends_at is None
            or campaign.reward_quantity != 1
            or campaign.reward_product_id is None
        ):
            raise HTTPException(409, "This lucky draw is not correctly configured.")

        prize_product = await db.scalar(
            select(Product).where(
                Product.id == campaign.reward_product_id,
                Product.is_active.is_(True),
            )
        )
        if prize_product is not None and prize_product.pricing_mode == "usdt":
            raise HTTPException(
                409, "USDT products cannot be used as lucky-draw prizes."
            )
        if prize_product is None or prize_product.available_quantity < 1:
            raise HTTPException(409, "The lucky-draw prize is currently unavailable.")

    existing_claim = await db.scalar(
        select(RewardClaim).where(
            RewardClaim.campaign_id == campaign.id,
            RewardClaim.customer_id == customer_id,
        )
    )

    if existing_claim is not None:
        raise HTTPException(409, "You have already claimed this campaign.")

    active_statuses = (
        RewardClaimStatus.RESERVED,
        RewardClaimStatus.LATE_RESERVED,
        RewardClaimStatus.APPROVED,
        RewardClaimStatus.AWARDED,
        RewardClaimStatus.REDEEMED,
        RewardClaimStatus.LATE_REDEEMED,
        RewardClaimStatus.FULFILLED,
    )

    claim_count = await db.scalar(
        select(func.count(RewardClaim.id)).where(
            RewardClaim.campaign_id == campaign.id,
            RewardClaim.status.in_(active_statuses),
        )
    )

    if campaign.max_claims is not None and claim_count >= campaign.max_claims:
        raise HTTPException(409, "This campaign has reached its claim limit.")

    # DRAW_ENTRY does not reserve a prize for every participant.
    # Lucky-draw prize budget is reserved separately at campaign setup.
    reserved_cost = (
        Decimal("0.00")
        if campaign.campaign_type == CampaignType.LUCKY_DRAW
        else campaign.reward_cost
    )

    raw_code = secrets.token_urlsafe(24)
    code_hash = hashlib.sha256(raw_code.encode("utf-8")).hexdigest()

    claim = RewardClaim(
        campaign_id=campaign.id,
        customer_id=customer_id,
        code_hash=code_hash,
        status=RewardClaimStatus.RESERVED,
        reserved_cost=reserved_cost,
        actual_cost=Decimal("0.00"),
        claimed_at=now,
        expires_at=campaign.ends_at,
    )

    db.add(claim)
    await db.flush()

    if reserved_cost > 0:
        await reserve_budget(
            db,
            campaign.id,
            reserved_cost,
            claim_id=claim.id,
            customer_id=customer_id,
            idempotency_key=f"claim:{claim.id}:reserve",
            note="Customer reward claim reservation",
        )

    return claim, raw_code


async def restore_expired_order_discount(
    db: AsyncSession,
    order,
    payment_id: uuid.UUID,
) -> None:
    """Restore an expired order's discount reservation for late payment approval."""
    claim_preview = await db.scalar(
        select(RewardClaim).where(RewardClaim.order_id == order.id)
    )
    if claim_preview is None or order.discount_amount <= 0:
        return

    campaign = await _lock_campaign(db, claim_preview.campaign_id)
    claim = await db.scalar(
        select(RewardClaim)
        .where(RewardClaim.id == claim_preview.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if claim is None or claim.order_id != order.id:
        raise HTTPException(409, "The expired order reward claim could not be verified.")

    if claim.status == RewardClaimStatus.LATE_RESERVED:
        reserve_transaction = await db.scalar(
            select(RewardTransaction).where(
                RewardTransaction.idempotency_key
                == f"claim:{claim.id}:late:{payment_id}:reserve"
            )
        )
        if (
            reserve_transaction is None
            or reserve_transaction.campaign_id != campaign.id
            or reserve_transaction.claim_id != claim.id
            or reserve_transaction.customer_id != claim.customer_id
            or reserve_transaction.order_id != order.id
            or reserve_transaction.transaction_type != RewardTransactionType.RESERVE
            or reserve_transaction.amount != claim.reserved_cost
            or reserve_transaction.currency != campaign.currency
        ):
            raise HTTPException(
                409,
                "The restored reward reservation could not be verified.",
            )
        return

    # Compatibility for orders expired before automatic reward release existed.
    if claim.status in (RewardClaimStatus.RESERVED, RewardClaimStatus.APPROVED):
        return

    if claim.status != RewardClaimStatus.CANCELLED:
        raise HTTPException(
            409,
            "The expired order's reward reservation cannot be restored.",
        )

    if claim.reserved_cost <= 0 or claim.reserved_cost < order.discount_amount:
        raise HTTPException(
            409,
            "The original reward reservation cannot cover the order discount.",
        )

    original_release = await db.scalar(
        select(RewardTransaction).where(
            RewardTransaction.idempotency_key == f"claim:{claim.id}:release"
        )
    )

    if (
        original_release is None
        or original_release.campaign_id != campaign.id
        or original_release.claim_id != claim.id
        or original_release.customer_id != claim.customer_id
        or original_release.order_id != order.id
        or original_release.transaction_type != RewardTransactionType.RELEASE
        or original_release.amount != claim.reserved_cost
        or original_release.currency != campaign.currency
    ):
        raise HTTPException(
            409,
            "The original reward-release ledger entry could not be verified.",
        )

    await reserve_budget(
        db,
        campaign.id,
        claim.reserved_cost,
        claim_id=claim.id,
        customer_id=claim.customer_id,
        order_id=order.id,
        idempotency_key=f"claim:{claim.id}:late:{payment_id}:reserve",
        note="Discount reservation restored for late payment approval",
    )
    claim.status = RewardClaimStatus.LATE_RESERVED


async def settle_order_discount(
    db: AsyncSession,
    order,
    payment_id: uuid.UUID | None = None,
) -> None:
    """Spend a bound discount reservation after the order is paid."""
    claim_preview = await db.scalar(
        select(RewardClaim).where(RewardClaim.order_id == order.id)
    )
    if claim_preview is None or order.discount_amount <= 0:
        return

    campaign = await _lock_campaign(db, claim_preview.campaign_id)
    claim = await db.scalar(
        select(RewardClaim)
        .where(RewardClaim.id == claim_preview.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if claim is None or claim.order_id != order.id:
        raise HTTPException(409, "The order reward claim could not be verified.")

    late_ledger = claim.status in (
        RewardClaimStatus.LATE_RESERVED,
        RewardClaimStatus.LATE_REDEEMED,
    )
    if late_ledger and payment_id is None:
        raise HTTPException(
            409,
            "Payment identification is required to settle a restored discount.",
        )

    ledger_prefix = (
        f"claim:{claim.id}:late:{payment_id}"
        if late_ledger
        else f"claim:{claim.id}"
    )

    if claim.status in (
        RewardClaimStatus.REDEEMED,
        RewardClaimStatus.LATE_REDEEMED,
    ):
        if claim.actual_cost is None or claim.actual_cost != order.discount_amount:
            raise HTTPException(
                409,
                "The redeemed reward amount does not match the order discount.",
            )

        spend_transaction = await db.scalar(
            select(RewardTransaction).where(
                RewardTransaction.idempotency_key == f"{ledger_prefix}:spend"
            )
        )
        if (
            spend_transaction is None
            or spend_transaction.campaign_id != campaign.id
            or spend_transaction.claim_id != claim.id
            or spend_transaction.customer_id != claim.customer_id
            or spend_transaction.order_id != order.id
            or spend_transaction.transaction_type != RewardTransactionType.SPEND
            or spend_transaction.amount != claim.actual_cost
            or spend_transaction.currency != campaign.currency
        ):
            raise HTTPException(
                409,
                "The redeemed reward is missing a valid spend ledger entry.",
            )

        unused_reservation = claim.reserved_cost - claim.actual_cost
        if unused_reservation < 0:
            raise HTTPException(
                409,
                "The redeemed reward exceeds its original reservation.",
            )

        if unused_reservation > 0:
            release_transaction = await db.scalar(
                select(RewardTransaction).where(
                    RewardTransaction.idempotency_key == f"{ledger_prefix}:release"
                )
            )
            if (
                release_transaction is None
                or release_transaction.campaign_id != campaign.id
                or release_transaction.claim_id != claim.id
                or release_transaction.customer_id != claim.customer_id
                or release_transaction.order_id != order.id
                or release_transaction.transaction_type != RewardTransactionType.RELEASE
                or release_transaction.amount != unused_reservation
                or release_transaction.currency != campaign.currency
            ):
                raise HTTPException(
                    409,
                    "The redeemed reward is missing a valid reservation-release ledger entry.",
                )
        return

    if claim.status not in (
        RewardClaimStatus.RESERVED,
        RewardClaimStatus.APPROVED,
        RewardClaimStatus.LATE_RESERVED,
    ):
        raise HTTPException(409, "The order reward claim is no longer redeemable.")

    actual_cost = order.discount_amount
    if actual_cost > claim.reserved_cost:
        raise HTTPException(409, "The reward reservation cannot cover the applied discount.")

    await spend_budget(
        db,
        campaign.id,
        actual_cost,
        claim_id=claim.id,
        customer_id=claim.customer_id,
        order_id=order.id,
        idempotency_key=f"{ledger_prefix}:spend",
        note="Discount redeemed on verified paid order",
    )

    unused_reservation = claim.reserved_cost - actual_cost
    if unused_reservation > 0:
        await release_budget(
            db,
            campaign.id,
            unused_reservation,
            claim_id=claim.id,
            customer_id=claim.customer_id,
            order_id=order.id,
            idempotency_key=f"{ledger_prefix}:release",
            note="Unused discount reservation released after redemption",
        )

    claim.actual_cost = actual_cost
    claim.status = (
        RewardClaimStatus.LATE_REDEEMED
        if late_ledger
        else RewardClaimStatus.REDEEMED
    )
    claim.redeemed_at = datetime.now(UTC)
    await enqueue_public_activity(
        db,
        f"discount_redeemed:{claim.id}:{order.id}",
        "discount_redeemed",
        campaign_name=campaign.name,
        amount=actual_cost,
        currency=campaign.currency,
    )

async def release_order_discount(
    db: AsyncSession,
    order,
    *,
    status: RewardClaimStatus = RewardClaimStatus.CANCELLED,
    payment_id: uuid.UUID | None = None,
) -> None:
    """Release a discount reservation when its bound order is cancelled."""
    claim_preview = await db.scalar(
        select(RewardClaim).where(RewardClaim.order_id == order.id)
    )
    if claim_preview is None:
        return

    campaign = await _lock_campaign(db, claim_preview.campaign_id)
    claim = await db.scalar(
        select(RewardClaim)
        .where(RewardClaim.id == claim_preview.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if claim is None or claim.order_id != order.id:
        return

    if claim.status not in (
        RewardClaimStatus.RESERVED,
        RewardClaimStatus.APPROVED,
        RewardClaimStatus.LATE_RESERVED,
    ):
        return

    if claim.status == RewardClaimStatus.LATE_RESERVED:
        if payment_id is None:
            raise HTTPException(
                409,
                "Payment identification is required to release a restored discount.",
            )
        release_key = f"claim:{claim.id}:late:{payment_id}:release"
    else:
        release_key = f"claim:{claim.id}:release"

    if claim.reserved_cost > 0:
        await release_budget(
            db,
            campaign.id,
            claim.reserved_cost,
            claim_id=claim.id,
            customer_id=claim.customer_id,
            order_id=order.id,
            idempotency_key=release_key,
            note="Discount reservation released because the order was cancelled",
        )

    claim.status = status


async def expire_standalone_reward_claims(
    db: AsyncSession,
    *,
    now: datetime | None = None,
    limit: int = 100,
) -> int:
    """Expire due standalone reservations and release their reserved budget.

    The caller owns the transaction and must commit or roll it back.
    Order-bound claims are deliberately excluded for late-payment recovery.
    """
    now = now or datetime.now(UTC)

    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Expiry timestamp must be timezone-aware.")

    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("Expiry batch limit must be a positive integer.")

    eligible_statuses = (
        RewardClaimStatus.RESERVED,
        RewardClaimStatus.APPROVED,
    )

    candidates = (
        await db.execute(
            select(RewardClaim.campaign_id, RewardClaim.id)
            .where(
                RewardClaim.status.in_(eligible_statuses),
                RewardClaim.order_id.is_(None),
                RewardClaim.expires_at.is_not(None),
                RewardClaim.expires_at <= now,
            )
            .order_by(
                RewardClaim.campaign_id,
                RewardClaim.expires_at,
                RewardClaim.id,
            )
            .limit(limit)
        )
    ).all()

    expired_count = 0

    for campaign_id, claim_id in candidates:
        campaign = await _lock_campaign(db, campaign_id)

        claim = await db.scalar(
            select(RewardClaim)
            .where(RewardClaim.id == claim_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if (
            claim is None
            or claim.campaign_id != campaign.id
            or claim.status not in eligible_statuses
            or claim.order_id is not None
            or claim.expires_at is None
            or claim.expires_at > now
        ):
            continue

        if claim.reserved_cost > 0:
            await release_budget(
                db,
                campaign.id,
                claim.reserved_cost,
                claim_id=claim.id,
                customer_id=claim.customer_id,
                idempotency_key=f"claim:{claim.id}:expire",
                note="Standalone reward claim expired",
            )

        claim.status = RewardClaimStatus.EXPIRED
        expired_count += 1

    return expired_count

async def expire_campaigns(
    db: AsyncSession,
    *,
    now: datetime | None = None,
    limit: int = 100,
) -> int:
    """Deactivate overdue active campaigns in a bounded, concurrent-safe batch.

    Lucky draws are excluded from this Phase 2 task.
    The caller owns the transaction and must commit or roll it back.
    """
    now = now or datetime.now(UTC)

    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Expiry timestamp must be timezone-aware.")

    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("Expiry batch limit must be a positive integer.")

    campaigns = (
        await db.scalars(
            select(RewardCampaign)
            .where(
                RewardCampaign.is_active.is_(True),
                RewardCampaign.campaign_type != CampaignType.LUCKY_DRAW,
                RewardCampaign.ends_at.is_not(None),
                RewardCampaign.ends_at <= now,
            )
            .order_by(RewardCampaign.ends_at, RewardCampaign.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
    ).all()

    for campaign in campaigns:
        campaign.is_active = False

    await db.flush()
    return len(campaigns)
