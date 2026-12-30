import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from types import SimpleNamespace

from bro_code_shared.phone_validation import phone_input_kind, valid_ethiopian_phone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.api.deps import DbSession, require_bot
from app.core.config import settings
from app.models import (
    AdminNotificationOutbox,
    CampaignNotificationEvent,
    CampaignNotificationOutbox,
    Cart,
    CartItem,
    Customer,
    Order,
    OrderAssignment,
    OrderStatus,
    Payment,
    PaymentMethod,
    PaymentStatus,
    Product,
    ProductNotificationEvent,
    ProductNotificationOutbox,
    PublicActivityOutbox,
    ReceivingAccount,
    RewardCustomerNotificationOutbox,
    SavedRecipient,
    WalletAccount,
    WalletDeposit,
    WalletDepositNotificationOutbox,
    WalletTransaction,
    WalletTransactionNotificationOutbox,
)
from app.models.admin_user import AdminUser
from app.models.order import OrderItem
from app.models.referral import ReferralInvite
from app.models.rewards import (
    CampaignType,
    Referral,
    ReferralStatus,
    RewardCampaign,
    RewardCampaignEventOutbox,
    RewardClaim,
    RewardClaimStatus,
    RewardDelivery,
    RewardDeliveryOutbox,
    RewardType,
)
from app.models.telegram_link_token import TelegramLinkToken
from app.models.wallet import WalletTransactionType
from app.schemas.order import (
    ActiveOrderOut,
    BotInfo,
    BotProfile,
    CartCheckoutIn,
    CartItemAddIn,
    CartItemOut,
    CartItemUpdateIn,
    CartOut,
    CartRewardPreviewIn,
    CustomerCryptoAddressesUpdate,
    CustomerOut,
    CustomerUpsert,
    OrderCreate,
    OrderCreated,
    OrderItemIn,
    OrderOut,
    OrderRewardPreviewIn,
    PaymentClaimIn,
    PaymentClaimResult,
    PaymentPublic,
    ReceivingAccountPublic,
    RewardPreviewOut,
    SavedRecipientCreate,
    SavedRecipientOut,
    SavedRecipientUpdate,
)
from app.schemas.payment import OrderAdminDetail, PaymentAdminOut
from app.schemas.referral import (
    BotReferralCampaignOut,
    BotReferralInviteCreate,
    BotReferralInviteOut,
    BotReferralProgressOut,
)
from app.schemas.rewards import (
    BotCampaignClaimIn,
    BotCampaignClaimOut,
    BotCampaignOut,
    BotLuckyDrawEntryOut,
    BotLuckyDrawOut,
    BotMilestoneProgressOut,
    BotMyRewardOut,
)
from app.schemas.wallet import (
    WalletDepositCreateIn,
    WalletDepositOut,
    WalletOut,
    WalletTransactionOut,
)
from app.services.admin_assignments import assign_paid_order, configured_admin_ids
from app.services.catalog import category_chain_active
from app.services.cbe_receipts import (
    CBEReceipt,
    CBEReceiptInvalid,
    CBEReceiptUnavailable,
    extract_cbe_receipt_id,
    extract_cbe_receipt_id_from_text,
    fetch_cbe_receipt,
)
from app.services.inventory import commit_order_inventory
from app.services.milestones import qualify_milestone_rewards_for_completed_order
from app.services.orders import (
    ALLOWED_TRANSITIONS,
    calculate_reward_discount,
    create_order,
    expire_if_due,
    expire_stale_orders,
    get_customer_order,
    load_order,
    lock_row,
    now_utc,
)
from app.services.payments import submit_claim
from app.services.public_activity import (
    enqueue_order_public_activity,
    enqueue_public_activity,
)
from app.services.referrals import (
    has_issued_referral_reward,
    qualify_referrals_for_completed_order,
)
from app.services.rewards import (
    create_customer_claim,
    release_order_discount,
    settle_order_discount,
)
from app.services.sms_parser import account_tail, extract_reference
from app.services.wallet import get_or_create_wallet_account, post_wallet_transaction
from app.services.wallet_deposits import (
    create_wallet_deposit,
    match_wallet_deposit,
    reconcile_cbe_wallet_deposit,
)
from app.services.wallet_transaction_notifications import (
    enqueue_wallet_transaction_notification,
)

router = APIRouter(prefix="/bot", tags=["bot (Telegram)"], dependencies=[Depends(require_bot)])

LIVE_STATUSES = (
    OrderStatus.PENDING_PAYMENT, OrderStatus.PAYMENT_SUBMITTED, OrderStatus.PAID, OrderStatus.PROCESSING,
)
DONE_STATUSES = (OrderStatus.COMPLETED, OrderStatus.CANCELLED, OrderStatus.EXPIRED, OrderStatus.REFUNDED)
MAX_SAVED_RECIPIENTS = 5


async def _customer(db, telegram_id: int) -> Customer:
    customer = await db.scalar(select(Customer).where(Customer.telegram_id == telegram_id))
    if customer is None:
        raise HTTPException(404, "Customer not registered")
    if customer.is_blocked:
        raise HTTPException(403, "Customer is blocked")
    return customer


async def _resolve_reference(
    payload: PaymentClaimIn,
    expected_amount,
    expected_currency: str,
) -> tuple[PaymentClaimIn, CBEReceipt | None, str | None]:
    """Resolve customer input and retain verified CBE receipt evidence."""
    supplied = (payload.reference or payload.pasted_text or "").strip()

    if payload.method == PaymentMethod.BANK_TRANSFER and supplied:
        is_cbe_receipt = (
            "mbreciept.cbe.com.et" in supplied.lower()
            or supplied.startswith("v2-")
        )

        if is_cbe_receipt:
            receipt_id = (
                extract_cbe_receipt_id_from_text(supplied)
                if "mbreciept.cbe.com.et" in supplied.lower()
                else supplied
            )
            if not receipt_id:
                raise HTTPException(
                    422,
                    detail={
                        "code": "invalid_cbe_receipt",
                        "message": "The CBE receipt link or ID is invalid",
                    },
                )

            try:
                receipt = await fetch_cbe_receipt(receipt_id)
            except CBEReceiptUnavailable:
                raise HTTPException(
                    503,
                    detail={
                        "code": "cbe_receipt_unavailable",
                        "message": "CBE receipt verification is temporarily unavailable. Please try again.",
                    },
                ) from None
            except CBEReceiptInvalid:
                raise HTTPException(
                    422,
                    detail={
                        "code": "invalid_cbe_receipt",
                        "message": "CBE could not validate this receipt",
                    },
                ) from None

            if receipt.status != "COMPLETED":
                raise HTTPException(
                    422,
                    detail={
                        "code": "cbe_receipt_not_completed",
                        "message": "This CBE transaction is not completed",
                    },
                )

            if receipt.currency.upper() != expected_currency.upper():
                raise HTTPException(
                    422,
                    detail={
                        "code": "cbe_receipt_wrong_currency",
                        "message": "The CBE receipt is not in ETB",
                    },
                )

            if receipt.amount_credited != expected_amount:
                raise HTTPException(
                    422,
                    detail={
                        "code": "cbe_receipt_amount_mismatch",
                        "message": "The credited amount on the CBE receipt does not match this order",
                    },
                )

            return (
                payload.model_copy(
                    update={
                        "reference": receipt.transaction_id,
                        "pasted_text": None,
                    }
                ),
                receipt,
                supplied,
            )

    if payload.reference:
        return payload, None, None

    if not (payload.pasted_text or "").strip():
        has_identity = (
            bool(account_tail(payload.payer_account))
            and bool((payload.payer_name or "").strip())
        )
        if payload.method == PaymentMethod.BANK_TRANSFER and has_identity:
            return payload, None, None
        raise HTTPException(
            422,
            detail={
                "code": "reference_not_found",
                "message": "A transaction reference is required",
            },
        )

    found = extract_reference(
        payload.pasted_text,
        prefer_cbe_bank=payload.method == PaymentMethod.BANK_TRANSFER,
    )
    if found:
        return payload.model_copy(update={"reference": found}), None, None

    has_identity = (
        bool(account_tail(payload.payer_account))
        and bool((payload.payer_name or "").strip())
    )
    if payload.method == PaymentMethod.BANK_TRANSFER and has_identity:
        return payload, None, None

    raise HTTPException(
        422,
        detail={
            "code": "reference_not_found",
            "message": "No transaction number was found in that text",
        },
    )


# ------------------------------------------------------------------ shop information
@router.get("/info", response_model=BotInfo)
async def info():
    return BotInfo(
        auto_verify_max_amount=settings.AUTO_VERIFY_MAX_AMOUNT,
        order_expiry_minutes=settings.ORDER_EXPIRY_MINUTES,
    )


@router.get("/receiving-accounts", response_model=list[ReceivingAccountPublic])
async def receiving_accounts(db: DbSession):
    return (await db.scalars(
        select(ReceivingAccount).where(ReceivingAccount.is_active.is_(True)).order_by(ReceivingAccount.created_at)
    )).all()


@router.get("/wallet", response_model=WalletOut)
async def my_wallet(telegram_id: int, db: DbSession):
    customer = await _customer(db, telegram_id)
    wallet = await db.scalar(
        select(WalletAccount).where(
            WalletAccount.customer_id == customer.id,
            WalletAccount.currency == "ETB",
        )
    )
    return WalletOut(
        balance=wallet.balance if wallet is not None else Decimal("0.00"),
        currency="ETB",
    )


@router.post(
    "/wallet/deposits",
    response_model=WalletDepositOut,
    status_code=201,
)
async def create_my_wallet_deposit(payload: WalletDepositCreateIn, db: DbSession):
    customer = await _customer(db, payload.telegram_id)
    method = PaymentMethod(payload.method)
    receipt = None
    receipt_input = None

    if method == PaymentMethod.BANK_TRANSFER:
        receipt_input = (payload.proof_url or "").strip()
        if not receipt_input.startswith("https://"):
            raise HTTPException(
                422,
                detail={
                    "code": "invalid_cbe_receipt",
                    "message": "A valid HTTPS CBE receipt link is required for CBE Bank Transfer deposits.",
                },
            )

        try:
            receipt_id = extract_cbe_receipt_id(receipt_input)
            receipt = await fetch_cbe_receipt(receipt_id)
        except CBEReceiptUnavailable:
            raise HTTPException(
                503,
                detail={
                    "code": "cbe_receipt_unavailable",
                    "message": "CBE receipt verification is temporarily unavailable. Please try again.",
                },
            ) from None
        except CBEReceiptInvalid:
            raise HTTPException(
                422,
                detail={
                    "code": "invalid_cbe_receipt",
                    "message": "CBE could not validate this receipt link.",
                },
            ) from None

    deposit = await create_wallet_deposit(
        db,
        customer_id=customer.id,
        amount=payload.amount,
        method=method,
        receiving_account_id=payload.receiving_account_id,
        claimed_reference=(
            receipt.transaction_id if receipt is not None else payload.reference
        ),
        payer_name=payload.payer_name,
        payer_phone=payload.payer_phone,
        payer_account=payload.payer_account,
        proof_url=payload.proof_url,
    )

    if receipt is not None:
        await reconcile_cbe_wallet_deposit(
            db,
            deposit.id,
            receipt,
            receipt_input,
        )
    else:
        await match_wallet_deposit(db, deposit.id)

    await db.commit()
    await db.refresh(deposit)
    return deposit


@router.get("/wallet/deposits", response_model=list[WalletDepositOut])
async def my_wallet_deposits(
    telegram_id: int,
    db: DbSession,
    limit: int = 10,
):
    customer = await _customer(db, telegram_id)
    return (await db.scalars(
        select(WalletDeposit)
        .where(WalletDeposit.customer_id == customer.id)
        .order_by(WalletDeposit.created_at.desc())
        .limit(min(max(limit, 1), 50))
    )).all()


@router.get(
    "/wallet/transactions",
    response_model=list[WalletTransactionOut],
)
async def my_wallet_transactions(
    telegram_id: int,
    db: DbSession,
    limit: int = 20,
):
    customer = await _customer(db, telegram_id)
    wallet = await db.scalar(
        select(WalletAccount).where(
            WalletAccount.customer_id == customer.id,
            WalletAccount.currency == "ETB",
        )
    )
    if wallet is None:
        return []
    return (await db.scalars(
        select(WalletTransaction)
        .where(WalletTransaction.wallet_account_id == wallet.id)
        .order_by(WalletTransaction.created_at.desc())
        .limit(min(max(limit, 1), 50))
    )).all()


@router.get("/campaigns", response_model=list[BotCampaignOut])
async def list_discount_campaigns(db: DbSession):
    now = now_utc()
    active_claim_statuses = (
        RewardClaimStatus.RESERVED,
        RewardClaimStatus.APPROVED,
        RewardClaimStatus.REDEEMED,
        RewardClaimStatus.FULFILLED,
    )

    rows = (await db.execute(
        select(
            RewardCampaign,
            func.count(RewardClaim.id).label("claim_count"),
        )
        .outerjoin(
            RewardClaim,
            and_(
                RewardClaim.campaign_id == RewardCampaign.id,
                RewardClaim.status.in_(active_claim_statuses),
            ),
        )
        .where(
            RewardCampaign.campaign_type == CampaignType.DISCOUNT,
            RewardCampaign.is_active.is_(True),
            RewardCampaign.starts_at <= now,
            or_(
                RewardCampaign.ends_at.is_(None),
                RewardCampaign.ends_at > now,
            ),
        )
        .group_by(RewardCampaign.id)
        .order_by(RewardCampaign.starts_at.desc())
    )).all()

    result = []
    for campaign, claim_count in rows:
        remaining = (
            None
            if campaign.max_claims is None
            else max(campaign.max_claims - claim_count, 0)
        )

        if remaining == 0:
            continue

        result.append(BotCampaignOut(
            id=campaign.id,
            name=campaign.name,
            description=campaign.description,
            reward_type=campaign.reward_type,
            reward_value=campaign.reward_value,
            currency=campaign.currency,
            max_discount_amount=campaign.max_discount_amount,
            minimum_purchase_amount=campaign.minimum_purchase_amount,
            minimum_paid_orders=campaign.minimum_paid_orders,
            starts_at=campaign.starts_at,
            ends_at=campaign.ends_at,
            remaining_claims=remaining,
        ))

    return result


@router.get(
    "/my-rewards",
    response_model=list[BotMyRewardOut],
)
async def list_my_rewards(
    telegram_id: int,
    db: DbSession,
):
    customer = await _customer(db, telegram_id)

    rows = (
        await db.execute(
            select(RewardClaim, RewardCampaign, RewardDelivery)
            .join(RewardCampaign, RewardCampaign.id == RewardClaim.campaign_id)
            .outerjoin(
                RewardDelivery,
                RewardDelivery.claim_id == RewardClaim.id,
            )
            .where(
                RewardClaim.customer_id == customer.id,
                RewardClaim.status.in_(
                    (
                        RewardClaimStatus.RESERVED,
                        RewardClaimStatus.LATE_RESERVED,
                        RewardClaimStatus.APPROVED,
                        RewardClaimStatus.AWARDED,
                        RewardClaimStatus.REDEEMED,
                        RewardClaimStatus.LATE_REDEEMED,
                        RewardClaimStatus.FULFILLED,
                    )
                ),
                RewardCampaign.campaign_type.in_(
                    (
                        CampaignType.REFERRAL,
                        CampaignType.MILESTONE,
                        CampaignType.PERSONAL_GIFT,
                    )
                ),
            )
            .order_by(RewardClaim.claimed_at.desc())
        )
    ).all()

    result = []
    for claim, campaign, delivery in rows:
        delivered = delivery is not None and delivery.status == "delivered"
        result.append(
            BotMyRewardOut(
                claim_id=claim.id,
                campaign_name=campaign.name,
                campaign_type=campaign.campaign_type,
                reward_type=campaign.reward_type,
                reward_value=campaign.reward_value,
                currency=campaign.currency,
                claim_status=claim.status.value,
                claimed_at=claim.claimed_at,
                delivery_status=delivery.status if delivery is not None else None,
                delivery_product_name=(
                    delivery.product_name_snapshot if delivery is not None else None
                ),
                delivery_quantity=delivery.quantity if delivery is not None else None,
                delivery_reference=(
                    delivery.delivery_reference if delivered else None
                ),
                delivery_notes=delivery.delivery_notes if delivered else None,
                delivery_details=(
                    delivery.delivery_details or {} if delivered else {}
                ),
            )
        )

    return result


@router.get(
    "/milestones/progress",
    response_model=list[BotMilestoneProgressOut],
)
async def list_milestone_progress(
    telegram_id: int,
    db: DbSession,
):
    customer = await _customer(db, telegram_id)
    now = now_utc()

    rows = (
        await db.execute(
            select(RewardCampaign, RewardClaim)
            .outerjoin(
                RewardClaim,
                and_(
                    RewardClaim.campaign_id == RewardCampaign.id,
                    RewardClaim.customer_id == customer.id,
                    RewardClaim.status.in_(
                        (
                            RewardClaimStatus.RESERVED,
                            RewardClaimStatus.LATE_RESERVED,
                            RewardClaimStatus.APPROVED,
                            RewardClaimStatus.AWARDED,
                            RewardClaimStatus.REDEEMED,
                            RewardClaimStatus.LATE_REDEEMED,
                            RewardClaimStatus.FULFILLED,
                        )
                    ),
                ),
            )
            .where(
                RewardCampaign.campaign_type == CampaignType.MILESTONE,
                or_(
                    and_(
                        RewardCampaign.is_active.is_(True),
                        RewardCampaign.starts_at <= now,
                        or_(
                            RewardCampaign.ends_at.is_(None),
                            RewardCampaign.ends_at > now,
                        ),
                    ),
                    RewardClaim.id.is_not(None),
                ),
            )
            .order_by(RewardCampaign.starts_at.desc())
        )
    ).all()

    result = []
    for campaign, claim in rows:
        order_filters = [
            Order.customer_id == customer.id,
            Order.status == OrderStatus.COMPLETED,
            Order.completed_at.is_not(None),
            Order.completed_at >= campaign.starts_at,
            Order.currency == campaign.currency,
        ]
        if campaign.ends_at is not None:
            order_filters.append(Order.completed_at < campaign.ends_at)

        completed_orders = await db.scalar(
            select(func.count(Order.id)).where(*order_filters)
        )

        result.append(
            BotMilestoneProgressOut(
                id=campaign.id,
                name=campaign.name,
                description=campaign.description,
                reward_type=campaign.reward_type,
                reward_value=campaign.reward_value,
                currency=campaign.currency,
                minimum_completed_orders=campaign.minimum_paid_orders,
                completed_orders=completed_orders or 0,
                starts_at=campaign.starts_at,
                ends_at=campaign.ends_at,
                claim_status=claim.status.value if claim is not None else None,
            )
        )

    return result


@router.post(
    "/campaigns/{campaign_id}/claim",
    response_model=BotCampaignClaimOut,
)
async def claim_discount_campaign(
    campaign_id: uuid.UUID,
    payload: BotCampaignClaimIn,
    db: DbSession,
):
    customer = await _customer(db, payload.telegram_id)

    campaign = await db.get(RewardCampaign, campaign_id)
    if campaign is None:
        raise HTTPException(404, "Campaign not found")
    if campaign.campaign_type != CampaignType.DISCOUNT:
        raise HTTPException(409, "This endpoint only supports discount campaigns.")

    claim, raw_code = await create_customer_claim(
        db,
        campaign_id,
        customer.id,
    )

    await db.commit()

    return BotCampaignClaimOut(
        claim_id=claim.id,
        campaign_id=campaign_id,
        code=raw_code,
        status=claim.status.value,
        claimed_at=claim.claimed_at,
        expires_at=claim.expires_at,
    )




@router.get("/lucky-draws", response_model=list[BotLuckyDrawOut])
async def list_lucky_draws(db: DbSession):
    now = now_utc()
    active_statuses = (
        RewardClaimStatus.RESERVED,
        RewardClaimStatus.APPROVED,
        RewardClaimStatus.AWARDED,
        RewardClaimStatus.REDEEMED,
        RewardClaimStatus.FULFILLED,
    )

    rows = (await db.execute(
        select(
            RewardCampaign,
            Product.name.label("prize_product_name"),
            func.count(RewardClaim.id).label("entry_count"),
        )
        .join(Product, Product.id == RewardCampaign.reward_product_id)
        .outerjoin(
            RewardClaim,
            and_(
                RewardClaim.campaign_id == RewardCampaign.id,
                RewardClaim.status.in_(active_statuses),
            ),
        )
        .where(
            RewardCampaign.campaign_type == CampaignType.LUCKY_DRAW,
            RewardCampaign.reward_type == RewardType.DRAW_ENTRY,
            RewardCampaign.is_active.is_(True),
            RewardCampaign.starts_at <= now,
            RewardCampaign.ends_at > now,
            Product.is_active.is_(True),
            Product.pricing_mode != "usdt",
            Product.stock_quantity - Product.reserved_quantity >= 1,
        )
        .group_by(RewardCampaign.id, Product.name)
        .order_by(RewardCampaign.ends_at.asc())
    )).all()

    result = []
    for campaign, prize_product_name, entry_count in rows:
        remaining = (
            None
            if campaign.max_claims is None
            else max(campaign.max_claims - entry_count, 0)
        )
        if remaining == 0:
            continue
        result.append(
            BotLuckyDrawOut(
                id=campaign.id,
                name=campaign.name,
                description=campaign.description,
                prize_product_name=prize_product_name,
                currency=campaign.currency,
                starts_at=campaign.starts_at,
                ends_at=campaign.ends_at,
                remaining_entries=remaining,
            )
        )
    return result


@router.post(
    "/lucky-draws/{campaign_id}/enter",
    response_model=BotLuckyDrawEntryOut,
)
async def enter_lucky_draw(
    campaign_id: uuid.UUID,
    payload: BotCampaignClaimIn,
    db: DbSession,
):
    customer = await _customer(db, payload.telegram_id)
    campaign = await db.get(RewardCampaign, campaign_id)
    if campaign is None:
        raise HTTPException(404, "Lucky draw not found")
    if campaign.campaign_type != CampaignType.LUCKY_DRAW:
        raise HTTPException(409, "This campaign is not a lucky draw")

    claim, _ = await create_customer_claim(
        db,
        campaign_id,
        customer.id,
    )
    await db.commit()

    return BotLuckyDrawEntryOut(
        entry_id=claim.id,
        campaign_id=campaign_id,
        status=claim.status.value,
        entered_at=claim.claimed_at,
        draw_at=campaign.ends_at,
    )


@router.get(
    "/referrals/campaigns",
    response_model=list[BotReferralCampaignOut],
)
async def list_referral_campaigns(db: DbSession):
    now = now_utc()
    campaigns = (await db.scalars(
        select(RewardCampaign)
        .where(
            RewardCampaign.campaign_type == CampaignType.REFERRAL,
            RewardCampaign.is_active.is_(True),
            RewardCampaign.starts_at <= now,
            or_(
                RewardCampaign.ends_at.is_(None),
                RewardCampaign.ends_at > now,
            ),
        )
        .order_by(RewardCampaign.starts_at.desc())
    )).all()

    return [
        BotReferralCampaignOut(
            campaign_id=campaign.id,
            name=campaign.name,
            description=campaign.description,
            reward_type=campaign.reward_type.value,
            reward_value=campaign.reward_value,
            reward_cost=campaign.reward_cost,
            currency=campaign.currency,
            referrals_required=campaign.referrals_required,
            minimum_qualifying_order_amount=campaign.minimum_qualifying_order_amount,
            eligible_product_names=[
                product.name for product in campaign.eligible_products
            ],
            max_winners=campaign.max_winners,
            starts_at=campaign.starts_at,
            ends_at=campaign.ends_at,
        )
        for campaign in campaigns
    ]


@router.get(
    "/referrals/progress",
    response_model=list[BotReferralProgressOut],
)
async def referral_progress(telegram_id: int, db: DbSession):
    customer = await _customer(db, telegram_id)
    now = now_utc()

    campaigns = (await db.scalars(
        select(RewardCampaign)
        .where(
            RewardCampaign.campaign_type == CampaignType.REFERRAL,
            RewardCampaign.is_active.is_(True),
            RewardCampaign.starts_at <= now,
            or_(
                RewardCampaign.ends_at.is_(None),
                RewardCampaign.ends_at > now,
            ),
        )
        .order_by(RewardCampaign.starts_at.desc())
    )).all()

    result = []

    for campaign in campaigns:
        status_rows = await db.execute(
            select(Referral.status, func.count(Referral.id))
            .where(
                Referral.campaign_id == campaign.id,
                Referral.referrer_customer_id == customer.id,
            )
            .group_by(Referral.status)
        )
        counts = {status: count for status, count in status_rows.all()}

        pending = counts.get(ReferralStatus.PENDING, 0)
        qualified = (
            counts.get(ReferralStatus.QUALIFIED, 0)
            + counts.get(ReferralStatus.REWARDED, 0)
        )

        claim = await db.scalar(
            select(RewardClaim).where(
                RewardClaim.campaign_id == campaign.id,
                RewardClaim.customer_id == customer.id,
            )
        )

        result.append(
            BotReferralProgressOut(
                campaign_id=campaign.id,
                name=campaign.name,
                description=campaign.description,
                reward_type=campaign.reward_type.value,
                reward_value=campaign.reward_value,
                reward_cost=campaign.reward_cost,
                currency=campaign.currency,
                referrals_required=campaign.referrals_required,
                minimum_qualifying_order_amount=campaign.minimum_qualifying_order_amount,
                eligible_product_names=[
                    product.name for product in campaign.eligible_products
                ],
                max_winners=campaign.max_winners,
                starts_at=campaign.starts_at,
                ends_at=campaign.ends_at,
                pending_referrals=pending,
                qualified_referrals=qualified,
                claim_status=claim.status.value if claim else None,
            )
        )

    return result


@router.post("/referrals/invites", response_model=BotReferralInviteOut)
async def create_referral_invite(
    payload: BotReferralInviteCreate,
    db: DbSession,
):
    customer = await _customer(db, payload.telegram_id)
    now = now_utc()

    campaign = await db.get(RewardCampaign, payload.campaign_id)
    if (
        campaign is None
        or campaign.campaign_type != CampaignType.REFERRAL
        or not campaign.is_active
        or campaign.starts_at > now
        or (campaign.ends_at is not None and campaign.ends_at <= now)
    ):
        raise HTTPException(404, "Active referral campaign not found.")

    if await has_issued_referral_reward(db, campaign.id, customer.id):
        raise HTTPException(
            409,
            "You have already received the reward available for this referral campaign.",
        )

    raw_token = secrets.token_urlsafe(32)
    invite = ReferralInvite(
        campaign_id=campaign.id,
        referrer_customer_id=customer.id,
        code_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
        expires_at=campaign.ends_at,
        is_active=True,
    )
    db.add(invite)
    await db.commit()

    return BotReferralInviteOut(
        campaign_id=campaign.id,
        start_parameter=raw_token,
        expires_at=invite.expires_at,
        name=campaign.name,
        description=campaign.description,
        eligible_product_names=[
            product.name for product in campaign.eligible_products
        ],
        reward_type=campaign.reward_type.value,
        reward_value=campaign.reward_value,
        currency=campaign.currency,
        referrals_required=campaign.referrals_required,
        minimum_qualifying_order_amount=campaign.minimum_qualifying_order_amount,
        max_winners=campaign.max_winners,
    )


# ------------------------------------------------------------------ customers
@router.put("/customers", response_model=CustomerOut)
async def upsert_customer(payload: CustomerUpsert, db: DbSession):
    customer = await db.scalar(
        select(Customer).where(Customer.telegram_id == payload.telegram_id)
    )
    is_new_customer = customer is None

    if is_new_customer:
        customer = Customer(
            telegram_id=payload.telegram_id,
            full_name=payload.full_name,
            telegram_username=payload.telegram_username,
            phone=payload.phone,
        )
        db.add(customer)
        await db.flush()
    else:
        customer.full_name = payload.full_name
        customer.telegram_username = payload.telegram_username
        if payload.phone:
            customer.phone = payload.phone

    if is_new_customer and payload.referral_code:
        code_hash = hashlib.sha256(
            payload.referral_code.encode()
        ).hexdigest()

        invite = await db.scalar(
            select(ReferralInvite)
            .where(
                ReferralInvite.code_hash == code_hash,
                ReferralInvite.is_active.is_(True),
            )
            .with_for_update()
        )

        if invite is not None:
            campaign = await db.get(RewardCampaign, invite.campaign_id)
            referrer = await db.get(Customer, invite.referrer_customer_id)
            now = now_utc()

            referrer_already_rewarded = (
                referrer is not None
                and await has_issued_referral_reward(
                    db, campaign.id, invite.referrer_customer_id
                )
            ) if campaign is not None else False

            invite_valid = (
                referrer is not None
                and not referrer_already_rewarded
                and not referrer.is_blocked
                and campaign is not None
                and campaign.campaign_type == CampaignType.REFERRAL
                and campaign.is_active
                and campaign.starts_at <= now
                and (
                    campaign.ends_at is None
                    or campaign.ends_at > now
                )
                and (
                    invite.expires_at is None
                    or invite.expires_at > now
                )
                and invite.referrer_customer_id != customer.id
            )

            if invite_valid:
                db.add(
                    Referral(
                        campaign_id=campaign.id,
                        referrer_customer_id=invite.referrer_customer_id,
                        referred_customer_id=customer.id,
                        status=ReferralStatus.PENDING,
                    )
                )

    if is_new_customer:
        await enqueue_public_activity(
            db,
            f"customer_registered:{customer.id}",
            "customer_registered",
        )

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            409,
            "Customer data conflicts with an existing record (phone or Telegram id).",
        )

    await db.refresh(customer)
    return customer


@router.get("/customers/notification-recipients", response_model=list[int])
async def notification_recipients(db: DbSession) -> list[int]:
    result = await db.scalars(
        select(Customer.telegram_id).where(
            Customer.telegram_id.is_not(None),
            Customer.is_blocked.is_(False),
        )
    )
    return list(result.all())


@router.get("/profile", response_model=BotProfile)
async def profile(telegram_id: int, db: DbSession):
    customer = await _customer(db, telegram_id)
    rows = (await db.execute(
        select(Order.status, func.count()).where(Order.customer_id == customer.id).group_by(Order.status)
    )).all()
    counts = {status: n for status, n in rows}
    return BotProfile(
        full_name=customer.full_name,
        telegram_username=customer.telegram_username,
        phone=customer.phone,
        bep20_address=customer.bep20_address,
        polygon_address=customer.polygon_address,
        telegram_id=telegram_id,
        member_since=customer.created_at,
        orders_total=sum(counts.values()),
        orders_completed=counts.get(OrderStatus.COMPLETED, 0),
    )


@router.put("/profile/crypto-addresses")
async def update_profile_crypto_addresses(
    payload: CustomerCryptoAddressesUpdate, db: DbSession
):
    customer = await _customer(db, payload.telegram_id)
    fields = payload.model_fields_set
    if "bep20_address" in fields:
        customer.bep20_address = payload.bep20_address
    if "polygon_address" in fields:
        customer.polygon_address = payload.polygon_address
    await db.commit()
    await db.refresh(customer)
    return {
        "bep20_address": customer.bep20_address,
        "polygon_address": customer.polygon_address,
    }


# ------------------------------------------------------------------ orders


# ------------------------------------------------------------------ persistent cart
async def _get_or_create_cart(db, customer: Customer) -> Cart:
    cart = await db.scalar(
        select(Cart)
        .options(selectinload(Cart.items).selectinload(CartItem.product))
        .where(Cart.customer_id == customer.id)
        .execution_options(populate_existing=True)
    )
    if cart is None:
        cart = Cart(customer_id=customer.id)
        db.add(cart)
        await db.flush()
        cart = await db.scalar(
            select(Cart)
            .options(selectinload(Cart.items).selectinload(CartItem.product))
            .where(Cart.id == cart.id)
            .execution_options(populate_existing=True)
        )
    return cart


async def _resolve_gift_recipient(
    db,
    customer: Customer,
    *,
    is_gift: bool,
    recipient_data: dict[str, str] | None,
    saved_recipient_id: uuid.UUID | None,
) -> dict[str, str] | None:
    has_data = recipient_data is not None
    has_saved_id = saved_recipient_id is not None

    if not is_gift:
        if has_data or has_saved_id:
            raise HTTPException(422, "Recipient details are only allowed for gift items")
        return None

    if has_data == has_saved_id:
        raise HTTPException(422, "A gift requires exactly one recipient source")

    if has_saved_id:
        recipient = await db.scalar(
            select(SavedRecipient).where(
                SavedRecipient.id == saved_recipient_id,
                SavedRecipient.customer_id == customer.id,
            )
        )
        if recipient is None:
            raise HTTPException(404, "Saved recipient not found")
        source = recipient.recipient_data
    else:
        source = recipient_data

    normalized = {
        key.strip(): value.strip()
        for key, value in (source or {}).items()
        if isinstance(key, str)
        and key.strip()
        and isinstance(value, str)
        and value.strip()
    }
    if not normalized:
        raise HTTPException(422, "Gift recipient details cannot be empty")
    return normalized


def _cart_line_unit_price(
    product: Product,
    face_value: int | None,
    quantity: int,
    is_gift: bool = False,
    usdt_amount: Decimal | None = None,
) -> Decimal:
    if product.pricing_mode == "usdt":
        if product.currency != "ETB":
            raise HTTPException(422, "USDT products must use ETB.")
        if product.usdt_rate is None or product.usdt_rate <= 0:
            raise HTTPException(422, "USDT product rate is not configured.")
        if usdt_amount is None or usdt_amount < Decimal(1):
            raise HTTPException(422, "USDT amount must be at least 1.")
        if usdt_amount.as_tuple().exponent < -6:
            raise HTTPException(422, "USDT amount supports up to 6 decimal places.")
        if quantity != 1 or face_value is not None:
            raise HTTPException(422, "USDT orders must use one amount and quantity 1.")
        if is_gift:
            raise HTTPException(422, "USDT products cannot be ordered as gifts.")
        return (usdt_amount * product.usdt_rate).quantize(
            Decimal(1), rounding=ROUND_CEILING
        )

    if usdt_amount is not None:
        raise HTTPException(422, "USDT amount is only valid for USDT products.")

    if product.pricing_mode == "mobile_card":
        if product.currency != "ETB":
            raise HTTPException(422, "Mobile Cards must use ETB.")
        if face_value is None or face_value < 50:
            raise HTTPException(422, "Mobile Card face value must be at least 50 ETB.")
        if quantity != 1:
            raise HTTPException(422, "Mobile Cards must have quantity 1.")
        if is_gift:
            raise HTTPException(422, "Mobile Cards cannot be ordered as gifts.")

        discount = Decimal(product.discount_percent)
        return (
            Decimal(face_value)
            * (Decimal(1) - discount / Decimal(100))
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    if face_value is not None:
        raise HTTPException(422, "Face value is only valid for Mobile Cards.")
    return product.price


def _cart_response(cart: Cart) -> CartOut:
    items = []
    subtotal = 0
    currency = None

    for line in cart.items:
        product = line.product
        if product is None:
            continue
        currency = currency or product.currency
        unit_price = _cart_line_unit_price(
            product,
            line.face_value,
            line.quantity,
            line.is_gift,
            line.usdt_amount,
        )
        subtotal += unit_price * line.quantity
        items.append(CartItemOut(
            id=line.id,
            product_id=product.id,
            product_name=product.name,
            pricing_mode=product.pricing_mode,
            unit_price=unit_price,
            currency=product.currency,
            quantity=line.quantity,
            face_value=line.face_value,
            usdt_amount=line.usdt_amount,
            usdt_rate=(
                product.usdt_rate if product.pricing_mode == "usdt" else None
            ),
            payable_etb=(
                unit_price if product.pricing_mode == "usdt" else None
            ),
            discount_percent=(
                product.discount_percent
                if product.pricing_mode == "mobile_card"
                else None
            ),
            customer_input=line.customer_input or {},
            is_gift=line.is_gift,
            recipient_data=line.recipient_data,
            input_fields=product.input_fields or [],
            stock_quantity=product.stock_quantity,
            available_quantity=(
                None if product.stock_quantity is None else max(
                    product.stock_quantity - (product.reserved_quantity or 0), 0
                )
            ),
        ))

    currencies = {item.currency for item in items}
    if len(currencies) > 1:
        currency = None

    return CartOut(
        id=cart.id,
        items=items,
        subtotal_amount=subtotal,
        currency=currency,
        updated_at=cart.updated_at,
    )


def _validated_product_input(product: Product, supplied: dict[str, str]) -> dict[str, str]:
    allowed = {}
    for field in product.input_fields or []:
        key = field["key"]
        value = (supplied.get(key) or "").strip()
        label = field.get("label", key)
        if field.get("required", True) and not value:
            raise HTTPException(
                422,
                f"'{label}' is required for {product.name}",
            )
        if value:
            kind = phone_input_kind(key, field.get("type"))
            if kind and not valid_ethiopian_phone(value, kind):
                raise HTTPException(
                    422,
                    f"'{label}' must be a valid Ethiopian phone number",
                )
            allowed[key] = value
    return allowed


@router.get("/cart", response_model=CartOut)
async def get_cart(telegram_id: int, db: DbSession):
    customer = await _customer(db, telegram_id)
    cart = await _get_or_create_cart(db, customer)
    await db.commit()
    return _cart_response(cart)


@router.post("/cart/reward-preview", response_model=RewardPreviewOut)
async def preview_cart_reward(payload: CartRewardPreviewIn, db: DbSession):
    customer = await _customer(db, payload.telegram_id)
    cart = await db.scalar(
        select(Cart)
        .options(selectinload(Cart.items).selectinload(CartItem.product))
        .where(Cart.customer_id == customer.id)
    )
    if cart is None or not cart.items:
        raise HTTPException(409, "Your cart is empty.")

    products = [line.product for line in cart.items]
    for product in products:
        if (
            product is None
            or not product.is_active
            or not await category_chain_active(db, product.category_id)
        ):
            raise HTTPException(
                422, "One or more products in your cart are unavailable."
            )

    currencies = {product.currency for product in products}
    if len(currencies) != 1:
        raise HTTPException(
            422, "All items in one cart must use the same currency"
        )
    currency = currencies.pop()
    preview_items = []
    subtotal = Decimal("0.00")
    for line in cart.items:
        unit_price = _cart_line_unit_price(
            line.product,
            line.face_value,
            line.quantity,
            line.is_gift,
            line.usdt_amount,
        )
        subtotal += unit_price * line.quantity
        preview_items.append(
            SimpleNamespace(
                product_id=line.product_id,
                quantity=line.quantity,
                unit_price=unit_price,
            )
        )

    try:
        _claim, eligible_subtotal, discount = await calculate_reward_discount(
            db, customer, payload.reward_code, currency, preview_items
        )
    except HTTPException as exc:
        return RewardPreviewOut(
            is_valid=False,
            message=str(exc.detail),
            subtotal_amount=subtotal,
            eligible_subtotal_amount=Decimal("0.00"),
            discount_amount=Decimal("0.00"),
            total_amount=subtotal,
            currency=currency,
        )

    return RewardPreviewOut(
        is_valid=True,
        message="Reward code applied. The discount will be revalidated at checkout.",
        subtotal_amount=subtotal,
        eligible_subtotal_amount=eligible_subtotal,
        discount_amount=discount,
        total_amount=subtotal - discount,
        currency=currency,
    )


@router.post("/orders/reward-preview", response_model=RewardPreviewOut)
async def preview_order_reward(payload: OrderRewardPreviewIn, db: DbSession):
    customer = await _customer(db, payload.telegram_id)
    product_ids = {line.product_id for line in payload.items}
    products = {
        product.id: product
        for product in (
            await db.scalars(select(Product).where(Product.id.in_(product_ids)))
        ).all()
    }

    if len(products) != len(product_ids):
        raise HTTPException(422, "One or more products are unavailable.")

    preview_items = []
    subtotal = Decimal("0.00")
    currencies = set()

    for line in payload.items:
        product = products[line.product_id]
        if (
            not product.is_active
            or not await category_chain_active(db, product.category_id)
        ):
            raise HTTPException(422, "One or more products are unavailable.")

        _validated_product_input(product, line.customer_input)
        currencies.add(product.currency)
        unit_price = _cart_line_unit_price(
            product,
            line.face_value,
            line.quantity,
            line.is_gift,
            line.usdt_amount,
        )
        subtotal += unit_price * line.quantity
        preview_items.append(
            SimpleNamespace(
                product_id=line.product_id,
                quantity=line.quantity,
                unit_price=unit_price,
            )
        )

    if len(currencies) != 1:
        raise HTTPException(422, "All items in one order must use the same currency.")

    currency = currencies.pop()
    try:
        _claim, eligible_subtotal, discount = await calculate_reward_discount(
            db, customer, payload.reward_code, currency, preview_items
        )
    except HTTPException as exc:
        return RewardPreviewOut(
            is_valid=False,
            message=str(exc.detail),
            subtotal_amount=subtotal,
            eligible_subtotal_amount=Decimal("0.00"),
            discount_amount=Decimal("0.00"),
            total_amount=subtotal,
            currency=currency,
        )

    return RewardPreviewOut(
        is_valid=True,
        message="Reward code applied. The discount will be revalidated at checkout.",
        subtotal_amount=subtotal,
        eligible_subtotal_amount=eligible_subtotal,
        discount_amount=discount,
        total_amount=subtotal - discount,
        currency=currency,
    )


@router.post("/cart/items", response_model=CartOut, status_code=201)
async def add_cart_item(payload: CartItemAddIn, telegram_id: int, db: DbSession):
    customer = await _customer(db, telegram_id)
    product = await db.scalar(
        select(Product).where(Product.id == payload.product_id).with_for_update()
    )
    if product is None or not product.is_active:
        raise HTTPException(404, "Product not found or unavailable")

    customer_input = _validated_product_input(product, payload.customer_input)
    _cart_line_unit_price(
        product,
        payload.face_value,
        payload.quantity,
        payload.is_gift,
        payload.usdt_amount,
    )
    recipient_data = await _resolve_gift_recipient(
        db,
        customer,
        is_gift=payload.is_gift,
        recipient_data=payload.recipient_data,
        saved_recipient_id=payload.saved_recipient_id,
    )
    cart = await _get_or_create_cart(db, customer)

    if any(line.product.currency != product.currency for line in cart.items if line.product):
        raise HTTPException(422, "All items in one cart must use the same currency")

    existing = next(
        (
            line for line in cart.items
            if line.product_id == product.id
            and (line.customer_input or {}) == customer_input
            and line.is_gift == payload.is_gift
            and (line.recipient_data or {}) == (recipient_data or {})
            and line.face_value == payload.face_value
        ),
        None,
    )
    if product.pricing_mode == "mobile_card":
        total_product_quantity = sum(
            (line.face_value or 0)
            for line in cart.items
            if line.product_id == product.id
        ) + (0 if existing else payload.face_value)
        stock_label = "ETB of Mobile Card face value"
    elif product.pricing_mode == "usdt":
        total_product_quantity = sum(
            (
                line.usdt_amount or Decimal(0)
                for line in cart.items
                if line.product_id == product.id and line.id != (
                    existing.id if existing else None
                )
            ),
            Decimal(0),
        ) + payload.usdt_amount
        stock_label = "USDT"
    else:
        total_product_quantity = sum(
            line.quantity for line in cart.items if line.product_id == product.id
        ) + payload.quantity
        stock_label = "units"

    if product.stock_quantity is not None:
        available = max(product.stock_quantity - (product.reserved_quantity or 0), 0)
        if total_product_quantity > available:
            raise HTTPException(
                409, f"Only {available} {stock_label} are currently available"
            )

    if existing:
        if product.pricing_mode == "usdt":
            existing.quantity = 1
            existing.usdt_amount = payload.usdt_amount
        elif product.pricing_mode != "mobile_card":
            existing.quantity += payload.quantity
    else:
        cart.items.append(CartItem(
            product_id=product.id,
            quantity=1 if product.pricing_mode == "usdt" else payload.quantity,
            face_value=payload.face_value,
            usdt_amount=payload.usdt_amount,
            customer_input=customer_input,
            is_gift=payload.is_gift,
            recipient_data=recipient_data,
        ))

    await db.commit()
    cart = await _get_or_create_cart(db, customer)
    return _cart_response(cart)


@router.patch("/cart/items/{item_id}", response_model=CartOut)
async def update_cart_item(
    item_id: uuid.UUID,
    payload: CartItemUpdateIn,
    telegram_id: int,
    db: DbSession,
):
    customer = await _customer(db, telegram_id)
    cart = await _get_or_create_cart(db, customer)
    line = next((item for item in cart.items if item.id == item_id), None)
    if line is None or line.product is None:
        raise HTTPException(404, "Cart item not found")

    if line.product.pricing_mode == "mobile_card":
        if payload.usdt_amount is not None:
            raise HTTPException(422, "USDT amount is only valid for USDT products.")
        if payload.quantity is not None and payload.quantity != 1:
            raise HTTPException(422, "Mobile Cards must have quantity 1.")
        if payload.is_gift is True or line.is_gift:
            raise HTTPException(422, "Mobile Cards cannot be ordered as gifts.")
        new_face_value = (
            payload.face_value if payload.face_value is not None else line.face_value
        )
        _cart_line_unit_price(line.product, new_face_value, 1, False)
        if line.product.stock_quantity is not None and new_face_value != line.face_value:
            available = max(
                line.product.stock_quantity - (line.product.reserved_quantity or 0), 0
            )
            other_face_value = sum(
                (item.face_value or 0)
                for item in cart.items
                if item.product_id == line.product_id and item.id != line.id
            )
            if other_face_value + new_face_value > available:
                raise HTTPException(
                    409,
                    f"Only {available} ETB of Mobile Card face value are currently available",
                )
        line.face_value = new_face_value
    elif line.product.pricing_mode == "usdt":
        if payload.face_value is not None:
            raise HTTPException(422, "Face value is only valid for Mobile Cards.")
        if payload.quantity is not None and payload.quantity != 1:
            raise HTTPException(422, "USDT orders must have quantity 1.")
        if line.is_gift or payload.is_gift is True:
            raise HTTPException(422, "USDT products cannot be ordered as gifts.")
        if payload.saved_recipient_id is not None or payload.recipient_data is not None:
            raise HTTPException(422, "USDT products cannot have gift recipients.")

        new_usdt_amount = (
            payload.usdt_amount
            if payload.usdt_amount is not None
            else line.usdt_amount
        )
        _cart_line_unit_price(
            line.product, None, 1, False, new_usdt_amount
        )

        if line.product.stock_quantity is not None:
            available = max(
                line.product.stock_quantity
                - (line.product.reserved_quantity or Decimal(0)),
                Decimal(0),
            )
            other_usdt_amount = sum(
                (
                    item.usdt_amount or Decimal(0)
                    for item in cart.items
                    if item.product_id == line.product_id and item.id != line.id
                ),
                Decimal(0),
            )
            if other_usdt_amount + new_usdt_amount > available:
                raise HTTPException(
                    409, f"Only {available} USDT are currently available"
                )

        line.quantity = 1
        line.usdt_amount = new_usdt_amount
    else:
        if payload.usdt_amount is not None:
            raise HTTPException(422, "USDT amount is only valid for USDT products.")
        if payload.face_value is not None:
            raise HTTPException(422, "Face value is only valid for Mobile Cards.")
        if payload.quantity is not None:
            if line.product.stock_quantity is not None:
                available = max(
                    line.product.stock_quantity - (line.product.reserved_quantity or 0), 0
                )
                other_product_quantity = sum(
                    item.quantity
                    for item in cart.items
                    if item.product_id == line.product_id and item.id != line.id
                )
                if other_product_quantity + payload.quantity > available:
                    raise HTTPException(409, f"Only {available} units are currently available")
            line.quantity = payload.quantity

    if payload.customer_input is not None:
        line.customer_input = _validated_product_input(
            line.product, payload.customer_input
        )

    if payload.saved_recipient_id is not None or payload.recipient_data is not None:
        if payload.is_gift is not True:
            raise HTTPException(422, "Set is_gift=true when changing gift recipient details")
        line.is_gift = True
        line.recipient_data = await _resolve_gift_recipient(
            db,
            customer,
            is_gift=True,
            recipient_data=payload.recipient_data,
            saved_recipient_id=payload.saved_recipient_id,
        )
    elif payload.is_gift is False:
        line.is_gift = False
        line.recipient_data = None
    elif payload.is_gift is True and not line.is_gift:
        raise HTTPException(422, "Provide recipient_data or saved_recipient_id when enabling a gift")

    await db.commit()
    cart = await _get_or_create_cart(db, customer)
    return _cart_response(cart)


@router.delete("/cart/items/{item_id}", response_model=CartOut)
async def remove_cart_item(item_id: uuid.UUID, telegram_id: int, db: DbSession):
    customer = await _customer(db, telegram_id)
    cart = await _get_or_create_cart(db, customer)
    line = next((item for item in cart.items if item.id == item_id), None)
    if line is None:
        raise HTTPException(404, "Cart item not found")
    await db.delete(line)
    await db.commit()
    cart = await _get_or_create_cart(db, customer)
    return _cart_response(cart)


@router.delete("/cart", response_model=CartOut)
async def clear_cart(telegram_id: int, db: DbSession):
    customer = await _customer(db, telegram_id)
    cart = await _get_or_create_cart(db, customer)
    for line in list(cart.items):
        await db.delete(line)
    await db.commit()
    cart = await _get_or_create_cart(db, customer)
    return _cart_response(cart)


# ------------------------------------------------------------------ saved recipients
@router.get("/saved-recipients", response_model=list[SavedRecipientOut])
async def list_saved_recipients(telegram_id: int, db: DbSession):
    customer = await _customer(db, telegram_id)
    return (await db.scalars(
        select(SavedRecipient)
        .where(SavedRecipient.customer_id == customer.id)
        .order_by(SavedRecipient.created_at.desc())
    )).all()


@router.post(
    "/saved-recipients",
    response_model=SavedRecipientOut,
    status_code=201,
)
async def create_saved_recipient(
    payload: SavedRecipientCreate,
    telegram_id: int,
    db: DbSession,
):
    customer = await _customer(db, telegram_id)
    recipient = SavedRecipient(
        customer_id=customer.id,
        label=payload.label.strip(),
        recipient_data={
            key: value.strip()
            for key, value in payload.recipient_data.items()
            if value and value.strip()
        },
    )
    if not recipient.recipient_data:
        raise HTTPException(422, "Recipient details cannot be empty")
    recipient_count = await db.scalar(
        select(func.count(SavedRecipient.id)).where(
            SavedRecipient.customer_id == customer.id
        )
    )
    if recipient_count >= MAX_SAVED_RECIPIENTS:
        raise HTTPException(
            409,
            "You can save up to 5 recipients. Delete one before adding another.",
        )
    db.add(recipient)
    await db.commit()
    await db.refresh(recipient)
    return recipient


@router.patch(
    "/saved-recipients/{recipient_id}",
    response_model=SavedRecipientOut,
)
async def update_saved_recipient(
    recipient_id: uuid.UUID,
    payload: SavedRecipientUpdate,
    telegram_id: int,
    db: DbSession,
):
    customer = await _customer(db, telegram_id)
    recipient = await db.scalar(
        select(SavedRecipient).where(
            SavedRecipient.id == recipient_id,
            SavedRecipient.customer_id == customer.id,
        )
    )
    if recipient is None:
        raise HTTPException(404, "Saved recipient not found")
    if payload.label is not None:
        recipient.label = payload.label.strip()
    if payload.recipient_data is not None:
        data = {
            key: value.strip()
            for key, value in payload.recipient_data.items()
            if value and value.strip()
        }
        if not data:
            raise HTTPException(422, "Recipient details cannot be empty")
        recipient.recipient_data = data
    await db.commit()
    await db.refresh(recipient)
    return recipient


@router.delete("/saved-recipients/{recipient_id}", status_code=204)
async def delete_saved_recipient(
    recipient_id: uuid.UUID,
    telegram_id: int,
    db: DbSession,
):
    customer = await _customer(db, telegram_id)
    recipient = await db.scalar(
        select(SavedRecipient).where(
            SavedRecipient.id == recipient_id,
            SavedRecipient.customer_id == customer.id,
        )
    )
    if recipient is None:
        raise HTTPException(404, "Saved recipient not found")
    await db.delete(recipient)
    await db.commit()


@router.post("/orders", response_model=OrderCreated, status_code=201)
async def place_order(payload: OrderCreate, db: DbSession):
    customer = await _customer(db, payload.telegram_id)
    resolved_items = []
    for line in payload.items:
        recipient_data = await _resolve_gift_recipient(
            db,
            customer,
            is_gift=line.is_gift,
            recipient_data=line.recipient_data,
            saved_recipient_id=line.saved_recipient_id,
        )
        resolved_items.append(
            line.model_copy(
                update={
                    "recipient_data": recipient_data,
                    "saved_recipient_id": None,
                }
            )
        )
    resolved_payload = payload.model_copy(update={"items": resolved_items})
    order = await create_order(db, customer, resolved_payload)
    accounts = (await db.scalars(
        select(ReceivingAccount).where(ReceivingAccount.is_active.is_(True))
    )).all()

    await db.commit()

    return OrderCreated(
        **OrderOut.model_validate(order).model_dump(),
        payment_accounts=[ReceivingAccountPublic.model_validate(a) for a in accounts],
    )




@router.post(
    "/cart/checkout",
    response_model=OrderCreated,
    status_code=201,
)
async def checkout_cart(payload: CartCheckoutIn, db: DbSession):
    customer = await _customer(db, payload.telegram_id)
    cart = await _get_or_create_cart(db, customer)

    if not cart.items:
        raise HTTPException(409, "Your cart is empty.")

    # Convert every cart line into the existing order-service input.
    order_payload = OrderCreate(
        telegram_id=payload.telegram_id,
        items=[
            OrderItemIn(
                product_id=line.product_id,
                quantity=line.quantity,
                face_value=line.face_value,
                usdt_amount=line.usdt_amount,
                customer_input=line.customer_input or {},
                is_gift=line.is_gift,
                recipient_data=line.recipient_data if line.is_gift else None,
            )
            for line in cart.items
        ],
        reward_code=payload.reward_code,
    )

    # Existing service performs product, input, currency, reward and inventory checks.
    order = await create_order(db, customer, order_payload)

    accounts = (await db.scalars(
        select(ReceivingAccount).where(ReceivingAccount.is_active.is_(True))
    )).all()

    # Order creation and cart clearing are atomic: either both commit or neither does.
    for line in list(cart.items):
        await db.delete(line)

    await db.commit()

    return OrderCreated(
        **OrderOut.model_validate(order).model_dump(),
        payment_accounts=[
            ReceivingAccountPublic.model_validate(account)
            for account in accounts
        ],
    )


@router.get("/orders", response_model=list[OrderOut])
async def my_orders(telegram_id: int, db: DbSession, limit: int = 10):
    customer = await _customer(db, telegram_id)
    await expire_stale_orders(db)
    await db.commit()
    stmt = (
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.customer_id == customer.id)
        .order_by(Order.created_at.desc())
        .limit(min(limit, 20))
    )
    return (await db.scalars(stmt)).all()


@router.get("/active-orders", response_model=list[ActiveOrderOut])
async def active_orders(db: DbSession, limit: int = 500):
    """Orders that are in progress, plus ones that finished in the last 15 minutes.

    The bot polls this one endpoint and messages customers when an order's state changes.
    """
    await expire_stale_orders(db)
    await db.commit()
    recent = now_utc() - timedelta(minutes=15)
    rows = (await db.execute(
        select(Order.id, Order.order_number, Order.status, Customer.telegram_id)
        .join(Customer, Customer.id == Order.customer_id)
        .where(
            Customer.telegram_id.is_not(None),
            or_(Order.status.in_(LIVE_STATUSES), and_(Order.status.in_(DONE_STATUSES), Order.updated_at >= recent)),
        )
        .order_by(Order.created_at.desc())
        .limit(min(limit, 1000))
    )).all()

    latest_payment = {}
    ids = [r.id for r in rows]
    if ids:
        payment_rows = (await db.execute(
            select(Payment.order_id, Payment.status).where(Payment.order_id.in_(ids)).order_by(Payment.created_at)
        )).all()
        for order_id, status in payment_rows:  # oldest first, so the last one wins
            latest_payment[order_id] = status

    return [
        ActiveOrderOut(
            order_number=r.order_number, telegram_id=r.telegram_id, status=r.status,
            payment_status=latest_payment.get(r.id),
        )
        for r in rows
    ]


@router.get("/orders/{order_number}", response_model=OrderOut)
async def get_order(order_number: str, telegram_id: int, db: DbSession):
    order = await get_customer_order(db, order_number, telegram_id)
    order = await lock_row(db, Order, order.id)
    await expire_if_due(db, order)
    await db.commit()
    return await load_order(db, order.id)


@router.post("/orders/{order_number}/payment", response_model=PaymentClaimResult, status_code=201)
async def submit_payment(order_number: str, payload: PaymentClaimIn, db: DbSession):
    await _customer(db, payload.telegram_id)
    order = await get_customer_order(db, order_number, payload.telegram_id)
    payload, cbe_receipt, receipt_input = await _resolve_reference(
        payload, order.total_amount, order.currency
    )
    payment = await submit_claim(
        db,
        order,
        payload,
        cbe_receipt=cbe_receipt,
        receipt_input=receipt_input,
    )
    order = await load_order(db, order.id)
    return PaymentClaimResult(payment=PaymentPublic.model_validate(payment), order_status=order.status)


@router.post(
    "/orders/{order_number}/wallet-payment",
    response_model=PaymentClaimResult,
)
async def pay_order_with_wallet(
    order_number: str,
    telegram_id: int,
    db: DbSession,
):
    customer = await _customer(db, telegram_id)
    order = await get_customer_order(db, order_number, telegram_id)
    order = await lock_row(db, Order, order.id)

    # Expiration and payment are serialized by the same order lock.
    await expire_if_due(db, order)
    if order.status == OrderStatus.EXPIRED:
        await db.commit()
        raise HTTPException(409, "This order has expired and cannot be paid.")

    # A successful retry returns the original payment, but only if its debit
    # ledger entry is present and matches the order.
    if order.status == OrderStatus.PAID:
        existing_payment = await db.scalar(
            select(Payment).where(
                Payment.order_id == order.id,
                Payment.method == PaymentMethod.WALLET,
                Payment.status == PaymentStatus.VERIFIED,
            )
        )
        if existing_payment is None:
            raise HTTPException(409, "This order has already been paid by another method.")

        wallet_account = await db.scalar(
            select(WalletAccount).where(
                WalletAccount.customer_id == customer.id,
                WalletAccount.currency == order.currency,
            )
        )
        ledger_entry = await db.scalar(
            select(WalletTransaction).where(
                WalletTransaction.idempotency_key == f"order-payment:{order.id}"
            )
        )
        if (
            wallet_account is None
            or ledger_entry is None
            or ledger_entry.wallet_account_id != wallet_account.id
            or ledger_entry.transaction_type != WalletTransactionType.DEBIT
            or ledger_entry.amount != order.total_amount
            or ledger_entry.currency != order.currency
            or ledger_entry.source_type != "order_payment"
            or ledger_entry.source_id != order.id
            or existing_payment.amount != order.total_amount
            or existing_payment.currency != order.currency
        ):
            raise HTTPException(409, "The wallet payment record could not be validated.")

        return PaymentClaimResult(
            payment=PaymentPublic.model_validate(existing_payment),
            order_status=order.status,
        )

    if order.status != OrderStatus.PENDING_PAYMENT:
        raise HTTPException(
            409,
            f"This order is {order.status.value} and cannot be paid with the wallet.",
        )

    if order.currency != "ETB":
        raise HTTPException(409, "Wallet checkout currently supports ETB orders only.")

    # Any existing external claim blocks wallet checkout. The order lock also
    # serializes this check against submit_claim().
    existing_payment = await db.scalar(
        select(Payment.id).where(Payment.order_id == order.id).limit(1)
    )
    if existing_payment is not None:
        raise HTTPException(409, "A payment has already been submitted for this order.")

    try:
        wallet_account = await get_or_create_wallet_account(
            db,
            customer.id,
            order.currency,
        )
        wallet_transaction = await post_wallet_transaction(
            db,
            wallet_account_id=wallet_account.id,
            transaction_type=WalletTransactionType.DEBIT,
            amount=order.total_amount,
            idempotency_key=f"order-payment:{order.id}",
            source_type="order_payment",
            source_id=order.id,
            note=f"Payment for order {order.order_number}",
        )
        await enqueue_wallet_transaction_notification(
            db, wallet_transaction, "wallet_debited"
        )

        payment = Payment(
            order_id=order.id,
            method=PaymentMethod.WALLET,
            status=PaymentStatus.VERIFIED,
            amount=order.total_amount,
            currency=order.currency,
            verification_method=None,
            verified_at=now_utc(),
        )
        db.add(payment)
        await db.flush()

        order.status = OrderStatus.PAID
        await commit_order_inventory(db, order)
        await settle_order_discount(db, order, payment.id)
        await assign_paid_order(db, order)

        # One commit: debit, payment, paid status, inventory, reward settlement,
        # admin assignment and notification outbox are atomic.
        await db.commit()
        await db.refresh(payment)

        return PaymentClaimResult(
            payment=PaymentPublic.model_validate(payment),
            order_status=order.status,
        )
    except Exception:
        await db.rollback()
        raise


@router.get("/orders/{order_number}/payment", response_model=PaymentPublic)
async def latest_payment(order_number: str, telegram_id: int, db: DbSession):
    order = await get_customer_order(db, order_number, telegram_id)
    payment = await db.scalar(
        select(Payment).where(Payment.order_id == order.id).order_by(Payment.created_at.desc()).limit(1)
    )
    if payment is None:
        raise HTTPException(404, "No payment submitted for this order yet")
    return payment


@router.post("/orders/{order_number}/cancel", response_model=OrderOut)
async def cancel_order(order_number: str, telegram_id: int, db: DbSession):
    order = await get_customer_order(db, order_number, telegram_id)
    order = await lock_row(db, Order, order.id)
    await expire_if_due(db, order)
    if order.status != OrderStatus.PENDING_PAYMENT:
        raise HTTPException(409, f"An order that is {order.status.value} cannot be cancelled here")
    order.status = OrderStatus.CANCELLED
    from app.services.inventory import release_order_inventory
    await release_order_inventory(db, order)
    await release_order_discount(db, order)
    order_items = list(
        await db.scalars(
            select(OrderItem).where(OrderItem.order_id == order.id)
        )
    )
    await enqueue_public_activity(
        db,
        f"order_cancelled:{order.id}",
        "order_cancelled",
        order_number=order.order_number,
        product_names=[item.product_name for item in order_items],
        amount=order.total_amount,
        currency=order.currency,
    )
    await db.commit()
    return await load_order(db, order.id)


# ------------------------------------------------------------------ dashboard account linking
class AdminLinkIn(BaseModel):
    code: str
    telegram_id: int


@router.post("/admin/link")
async def link_dashboard_admin(payload: AdminLinkIn, db: DbSession):
    # The shared bot key authenticates the bot service; this check validates
    # the Telegram identity against the configured administrator allowlist.
    if payload.telegram_id not in configured_admin_ids():
        raise HTTPException(403, "Account linking failed")

    code = payload.code.strip().upper()
    if len(code) != 16 or any(char not in "0123456789ABCDEF" for char in code):
        raise HTTPException(400, "Invalid or expired linking code")

    token_hash = hashlib.sha256(code.encode()).hexdigest()

    # Read the token first to identify its dashboard account.
    token = await db.scalar(
        select(TelegramLinkToken).where(
            TelegramLinkToken.token_hash == token_hash
        )
    )
    now = datetime.now(UTC)
    if token is None or token.used_at is not None or token.expires_at <= now:
        raise HTTPException(400, "Invalid or expired linking code")

    # Lock order is always admin first, then token, avoiding lock-order deadlocks
    # with simultaneous dashboard code-generation requests.
    admin = await db.scalar(
        select(AdminUser)
        .where(AdminUser.id == token.admin_id)
        .with_for_update()
    )
    if admin is None or not admin.is_active:
        raise HTTPException(400, "Account linking failed")

    token = await db.scalar(
        select(TelegramLinkToken)
        .where(TelegramLinkToken.token_hash == token_hash)
        .with_for_update()
    )
    now = datetime.now(UTC)
    if token is None or token.admin_id != admin.id or token.used_at is not None or token.expires_at <= now:
        raise HTTPException(400, "Invalid or expired linking code")

    if admin.telegram_id is not None and admin.telegram_id != payload.telegram_id:
        raise HTTPException(409, "Dashboard account is already linked")

    # A Telegram identity cannot be attached to a different dashboard account.
    existing = await db.scalar(
        select(AdminUser.id).where(
            AdminUser.telegram_id == payload.telegram_id,
            AdminUser.id != admin.id,
        )
    )
    if existing is not None:
        raise HTTPException(409, "Telegram account is already linked")

    token.used_at = now
    admin.telegram_id = payload.telegram_id
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Account linking failed")

    return {"linked": True}


# ------------------------------------------------------------------ admin actions from Telegram
class AdminStatusIn(BaseModel):
    status: OrderStatus


ADMIN_TARGETS = (OrderStatus.PROCESSING, OrderStatus.COMPLETED)


def _require_admin(admin_telegram_id: int) -> None:
    """Validate the Telegram identity independently of the shared bot API key."""
    if admin_telegram_id not in configured_admin_ids():
        raise HTTPException(403, "Telegram account is not an authorized admin")


async def _require_assigned_order(db, order: Order, admin_telegram_id: int) -> OrderAssignment:
    assignment = await db.scalar(
        select(OrderAssignment).where(
            OrderAssignment.order_id == order.id,
            OrderAssignment.assigned_admin_telegram_id == admin_telegram_id,
        )
    )
    if assignment is None:
        raise HTTPException(404, "Order not found or not assigned to this admin")
    return assignment


async def _admin_detail(db, order: Order) -> OrderAdminDetail:
    customer = await db.get(Customer, order.customer_id)
    payments = (await db.scalars(
        select(Payment).where(Payment.order_id == order.id).order_by(Payment.created_at)
    )).all()
    return OrderAdminDetail(
        **OrderOut.model_validate(order).model_dump(),
        customer=CustomerOut.model_validate(customer),
        payments=[PaymentAdminOut.model_validate(p) for p in payments],
    )


@router.get("/admin/todo", response_model=list[OrderAdminDetail])
async def admin_todo(
    db: DbSession,
    admin_telegram_id: int,
    limit: int = 20,
):
    """Return only paid/processing orders assigned to this authenticated admin."""
    _require_admin(admin_telegram_id)

    orders = (await db.scalars(
        select(Order)
        .join(OrderAssignment, OrderAssignment.order_id == Order.id)
        .options(selectinload(Order.items))
        .where(
            OrderAssignment.assigned_admin_telegram_id == admin_telegram_id,
            Order.status.in_((OrderStatus.PAID, OrderStatus.PROCESSING)),
        )
        .order_by(Order.created_at)
        .limit(max(1, min(limit, 50)))
    )).all()

    return [await _admin_detail(db, order) for order in orders]


@router.get("/admin/orders/{order_number}", response_model=OrderAdminDetail)
async def admin_order(
    order_number: str,
    admin_telegram_id: int,
    db: DbSession,
):
    _require_admin(admin_telegram_id)

    order = await db.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.order_number == order_number.strip().upper())
    )
    if order is None:
        raise HTTPException(404, "Order not found")

    await _require_assigned_order(db, order, admin_telegram_id)
    return await _admin_detail(db, order)


@router.post("/admin/orders/{order_number}/status", response_model=OrderAdminDetail)
async def admin_set_status(
    order_number: str,
    payload: AdminStatusIn,
    admin_telegram_id: int,
    db: DbSession,
):
    _require_admin(admin_telegram_id)

    if payload.status not in ADMIN_TARGETS:
        raise HTTPException(422, "Only 'processing' or 'completed' can be set here")

    order_id = await db.scalar(
        select(Order.id).where(Order.order_number == order_number.strip().upper())
    )
    if order_id is None:
        raise HTTPException(404, "Order not found")

    # Lock the order before checking its assignment and changing its status.
    order = await lock_row(db, Order, order_id)
    assignment = await _require_assigned_order(db, order, admin_telegram_id)

    if payload.status not in ALLOWED_TRANSITIONS[order.status]:
        raise HTTPException(
            409,
            f"Cannot move an order from {order.status.value} to {payload.status.value}",
        )

    previous_status = order.status
    order.status = payload.status
    if (
        payload.status == OrderStatus.PROCESSING
        and previous_status != OrderStatus.PROCESSING
    ):
        await enqueue_order_public_activity(db, order, "order_confirmed")

    if (
        payload.status == OrderStatus.COMPLETED
        and previous_status != OrderStatus.COMPLETED
    ):
        order.completed_at = now_utc()
        await enqueue_public_activity(
            db,
            f"delivery_completed:{order.id}",
            "delivery_completed",
            order_number=order.order_number,
        )

    if payload.status == OrderStatus.COMPLETED:
        assignment.fulfilled_by_telegram_id = admin_telegram_id
        assignment.fulfilled_at = now_utc()

    if (
        payload.status == OrderStatus.COMPLETED
        and previous_status != OrderStatus.COMPLETED
    ):
        await qualify_referrals_for_completed_order(db, order)
        await qualify_milestone_rewards_for_completed_order(db, order)

    await db.commit()
    return await _admin_detail(db, await load_order(db, order_id))


# ------------------------------------------------------------------ durable admin notification outbox
class OutboxLeaseIn(BaseModel):
    lease_token: uuid.UUID


class OutboxFailureIn(OutboxLeaseIn):
    error: str = "Telegram delivery failed"


async def _locked_outbox(
    db: DbSession,
    outbox_id: uuid.UUID,
    lease_token: uuid.UUID,
) -> AdminNotificationOutbox:
    row = await db.scalar(
        select(AdminNotificationOutbox)
        .where(AdminNotificationOutbox.id == outbox_id)
        .with_for_update()
    )
    now = now_utc()

    if (
        row is None
        or row.lease_token != lease_token
        or row.locked_until is None
        or row.locked_until <= now
        or row.status != "pending"
    ):
        raise HTTPException(409, "Outbox lease is invalid or expired")

    return row


@router.post("/admin/outbox/claim")
async def claim_admin_outbox(db: DbSession, limit: int = 20):
    """Claim due notifications for delivery by the Telegram bot."""
    now = now_utc()

    stmt = (
        select(AdminNotificationOutbox, Order)
        .join(
            OrderAssignment,
            OrderAssignment.id == AdminNotificationOutbox.assignment_id,
        )
        .join(Order, Order.id == OrderAssignment.order_id)
        .options(selectinload(Order.items))
        .where(
            AdminNotificationOutbox.status == "pending",
            AdminNotificationOutbox.next_attempt_at <= now,
            or_(
                AdminNotificationOutbox.locked_until.is_(None),
                AdminNotificationOutbox.locked_until <= now,
            ),
        )
        .order_by(
            AdminNotificationOutbox.next_attempt_at,
            AdminNotificationOutbox.created_at,
        )
        .limit(max(1, min(limit, 50)))
        .with_for_update(skip_locked=True, of=AdminNotificationOutbox)
    )

    rows = (await db.execute(stmt)).all()
    claimed = []

    for outbox, order in rows:
        token = uuid.uuid4()
        outbox.lease_token = token
        outbox.locked_until = now + timedelta(minutes=2)
        outbox.attempts += 1
        claimed.append((outbox, order, token))

    await db.commit()

    result = []
    for outbox, order, token in claimed:
        detail = await _admin_detail(db, order)
        result.append({
            "outbox_id": str(outbox.id),
            "lease_token": str(token),
            "assigned_admin_telegram_id": outbox.assigned_admin_telegram_id,
            "attempts": outbox.attempts,
            "order": detail.model_dump(mode="json"),
        })

    return result


@router.post("/admin/outbox/{outbox_id}/sent")
async def acknowledge_admin_outbox_sent(
    outbox_id: uuid.UUID,
    payload: OutboxLeaseIn,
    db: DbSession,
):
    row = await _locked_outbox(db, outbox_id, payload.lease_token)
    row.status = "sent"
    row.sent_at = now_utc()
    row.locked_until = None
    row.lease_token = None
    row.last_error = None
    await db.commit()
    return {"status": "sent"}


@router.post("/admin/outbox/{outbox_id}/failed")
async def acknowledge_admin_outbox_failed(
    outbox_id: uuid.UUID,
    payload: OutboxFailureIn,
    db: DbSession,
):
    row = await _locked_outbox(db, outbox_id, payload.lease_token)

    # Retry the same assignment with exponential backoff, capped at 30 minutes.
    delay_seconds = min(1800, 30 * (2 ** min(max(row.attempts - 1, 0), 10)))
    row.status = "pending"
    row.next_attempt_at = now_utc() + timedelta(seconds=delay_seconds)
    row.locked_until = None
    row.lease_token = None
    row.last_error = payload.error[:1000]

    await db.commit()
    return {
        "status": "pending",
        "retry_after_seconds": delay_seconds,
        "assigned_admin_telegram_id": row.assigned_admin_telegram_id,
    }




# ------------------------------------------------------------------ campaign event notification outbox
async def _locked_campaign_event_outbox(
    db: DbSession,
    outbox_id: uuid.UUID,
    lease_token: uuid.UUID,
) -> RewardCampaignEventOutbox:
    row = await db.scalar(
        select(RewardCampaignEventOutbox)
        .where(RewardCampaignEventOutbox.id == outbox_id)
        .with_for_update()
    )
    now = now_utc()

    if (
        row is None
        or row.lease_token != lease_token
        or row.locked_until is None
        or row.locked_until <= now
        or row.status != "pending"
    ):
        raise HTTPException(409, "Campaign event outbox lease is invalid or expired")

    return row


@router.post("/admin/campaign-events/outbox/claim")
async def claim_campaign_event_outbox(db: DbSession, limit: int = 20):
    """Claim due campaign events for Telegram admin notification."""
    now = now_utc()
    stmt = (
        select(RewardCampaignEventOutbox, RewardCampaign)
        .join(
            RewardCampaign,
            RewardCampaign.id == RewardCampaignEventOutbox.campaign_id,
        )
        .where(
            RewardCampaignEventOutbox.status == "pending",
            RewardCampaignEventOutbox.next_attempt_at <= now,
            or_(
                RewardCampaignEventOutbox.locked_until.is_(None),
                RewardCampaignEventOutbox.locked_until <= now,
            ),
        )
        .order_by(
            RewardCampaignEventOutbox.next_attempt_at,
            RewardCampaignEventOutbox.created_at,
        )
        .limit(max(1, min(limit, 50)))
        .with_for_update(
            skip_locked=True,
            of=RewardCampaignEventOutbox,
        )
    )

    rows = (await db.execute(stmt)).all()
    claimed = []

    for outbox, campaign in rows:
        token = uuid.uuid4()
        outbox.lease_token = token
        outbox.locked_until = now + timedelta(minutes=2)
        outbox.attempts += 1
        claimed.append((outbox, campaign, token))

    await db.commit()

    return [
        {
            "outbox_id": str(outbox.id),
            "lease_token": str(token),
            "event_type": outbox.event_type,
            "attempts": outbox.attempts,
            "campaign": {
                "id": str(campaign.id),
                "name": campaign.name,
                "campaign_type": campaign.campaign_type.value,
                "max_winners": campaign.max_winners,
            },
        }
        for outbox, campaign, token in claimed
    ]


@router.post("/admin/campaign-events/outbox/{outbox_id}/sent")
async def acknowledge_campaign_event_sent(
    outbox_id: uuid.UUID,
    payload: OutboxLeaseIn,
    db: DbSession,
):
    row = await _locked_campaign_event_outbox(
        db, outbox_id, payload.lease_token
    )
    row.status = "sent"
    row.sent_at = now_utc()
    row.locked_until = None
    row.lease_token = None
    row.last_error = None
    await db.commit()
    return {"status": "sent"}


@router.post("/admin/campaign-events/outbox/{outbox_id}/failed")
async def acknowledge_campaign_event_failed(
    outbox_id: uuid.UUID,
    payload: OutboxFailureIn,
    db: DbSession,
):
    row = await _locked_campaign_event_outbox(
        db, outbox_id, payload.lease_token
    )
    delay_seconds = min(
        1800, 30 * (2 ** min(max(row.attempts - 1, 0), 10))
    )
    row.status = "pending"
    row.next_attempt_at = now_utc() + timedelta(seconds=delay_seconds)
    row.locked_until = None
    row.lease_token = None
    row.last_error = payload.error[:1000]
    await db.commit()
    return {
        "status": "pending",
        "retry_after_seconds": delay_seconds,
    }


@router.post("/admin/reward-deliveries/outbox/claim")
async def claim_reward_delivery_outbox(db: DbSession, limit: int = 20):
    """Claim due manual reward-delivery alerts for Telegram administrators."""
    now = now_utc()
    stmt = (
        select(
            RewardDeliveryOutbox,
            RewardClaim,
            RewardCampaign,
            RewardDelivery,
        )
        .join(RewardClaim, RewardClaim.id == RewardDeliveryOutbox.claim_id)
        .join(RewardCampaign, RewardCampaign.id == RewardClaim.campaign_id)
        .outerjoin(RewardDelivery, RewardDelivery.claim_id == RewardClaim.id)
        .where(
            RewardDeliveryOutbox.status == "pending",
            RewardDeliveryOutbox.next_attempt_at <= now,
            or_(
                RewardDeliveryOutbox.locked_until.is_(None),
                RewardDeliveryOutbox.locked_until <= now,
            ),
        )
        .order_by(
            RewardDeliveryOutbox.next_attempt_at,
            RewardDeliveryOutbox.created_at,
        )
        .limit(max(1, min(limit, 50)))
        .with_for_update(skip_locked=True, of=RewardDeliveryOutbox)
    )

    rows = (await db.execute(stmt)).all()
    claimed = []

    for outbox, claim, campaign, delivery in rows:
        if delivery is None or delivery.status != "pending":
            outbox.status = "sent"
            outbox.sent_at = now
            outbox.locked_until = None
            outbox.lease_token = None
            outbox.last_error = None
            continue

        token = uuid.uuid4()
        outbox.lease_token = token
        outbox.locked_until = now + timedelta(minutes=2)
        outbox.attempts += 1

        claimed.append({
            "outbox_id": str(outbox.id),
            "lease_token": str(token),
            "attempts": outbox.attempts,
            "claim_id": str(claim.id),
            "campaign": {
                "id": str(campaign.id),
                "name": campaign.name,
                "campaign_type": campaign.campaign_type.value,
                "reward_type": campaign.reward_type.value,
            },
            "delivery": {
                "product_name": delivery.product_name_snapshot,
                "quantity": delivery.quantity,
                "customer": delivery.customer_snapshot,
            },
        })

    await db.commit()
    return claimed


async def _locked_reward_delivery_outbox(
    db: DbSession,
    outbox_id: uuid.UUID,
    lease_token: uuid.UUID,
) -> RewardDeliveryOutbox:
    row = await db.scalar(
        select(RewardDeliveryOutbox)
        .where(RewardDeliveryOutbox.id == outbox_id)
        .with_for_update()
    )
    now = now_utc()

    if (
        row is None
        or row.lease_token != lease_token
        or row.locked_until is None
        or row.locked_until <= now
        or row.status != "pending"
    ):
        raise HTTPException(
            409, "Reward delivery outbox lease is invalid or expired"
        )

    return row


@router.post("/admin/reward-deliveries/outbox/{outbox_id}/sent")
async def acknowledge_reward_delivery_sent(
    outbox_id: uuid.UUID,
    payload: OutboxLeaseIn,
    db: DbSession,
):
    row = await _locked_reward_delivery_outbox(
        db, outbox_id, payload.lease_token
    )
    row.status = "sent"
    row.sent_at = now_utc()
    row.locked_until = None
    row.lease_token = None
    row.last_error = None
    await db.commit()
    return {"status": "sent"}


@router.post("/admin/reward-deliveries/outbox/{outbox_id}/failed")
async def acknowledge_reward_delivery_failed(
    outbox_id: uuid.UUID,
    payload: OutboxFailureIn,
    db: DbSession,
):
    row = await _locked_reward_delivery_outbox(
        db, outbox_id, payload.lease_token
    )
    delay_seconds = min(
        1800, 30 * (2 ** min(max(row.attempts - 1, 0), 10))
    )
    row.status = "pending"
    row.next_attempt_at = now_utc() + timedelta(seconds=delay_seconds)
    row.locked_until = None
    row.lease_token = None
    row.last_error = payload.error[:1000]
    await db.commit()
    return {
        "status": "pending",
        "retry_after_seconds": delay_seconds,
    }


# ------------------------------------------------------------------ product notification outbox
class ProductNotificationFailureIn(OutboxLeaseIn):
    error: str = "Telegram delivery failed"
    permanent: bool = False


async def _locked_product_notification_outbox(
    db: DbSession,
    outbox_id: uuid.UUID,
    lease_token: uuid.UUID,
) -> ProductNotificationOutbox:
    row = await db.scalar(
        select(ProductNotificationOutbox)
        .where(ProductNotificationOutbox.id == outbox_id)
        .with_for_update()
    )
    now = now_utc()

    if (
        row is None
        or row.lease_token != lease_token
        or row.locked_until is None
        or row.locked_until <= now
        or row.status != "pending"
    ):
        raise HTTPException(409, "Product notification lease is invalid or expired")

    return row


@router.post("/product-notifications/outbox/claim")
async def claim_product_notification_outbox(db: DbSession, limit: int = 20):
    """Claim due product notifications for Telegram delivery."""
    now = now_utc()

    stmt = (
        select(
            ProductNotificationOutbox,
            ProductNotificationEvent,
            Customer,
        )
        .join(
            ProductNotificationEvent,
            ProductNotificationEvent.id == ProductNotificationOutbox.event_id,
        )
        .join(
            Customer,
            Customer.id == ProductNotificationOutbox.customer_id,
        )
        .where(
            ProductNotificationOutbox.status == "pending",
            ProductNotificationOutbox.next_attempt_at <= now,
            or_(
                ProductNotificationOutbox.locked_until.is_(None),
                ProductNotificationOutbox.locked_until <= now,
            ),
        )
        .order_by(
            ProductNotificationOutbox.next_attempt_at,
            ProductNotificationOutbox.created_at,
        )
        .limit(max(1, min(limit, 50)))
        .with_for_update(
            skip_locked=True,
            of=ProductNotificationOutbox,
        )
    )

    rows = (await db.execute(stmt)).all()
    result = []

    for outbox, event, customer in rows:
        token = uuid.uuid4()
        outbox.lease_token = token
        outbox.locked_until = now + timedelta(minutes=2)
        outbox.attempts += 1

        result.append({
            "outbox_id": str(outbox.id),
            "lease_token": str(token),
            "attempts": outbox.attempts,
            "customer_telegram_id": customer.telegram_id,
            "event_type": event.event_type,
            "product": event.product_snapshot,
        })

    await db.commit()
    return result


@router.post("/product-notifications/outbox/{outbox_id}/sent")
async def acknowledge_product_notification_sent(
    outbox_id: uuid.UUID,
    payload: OutboxLeaseIn,
    db: DbSession,
):
    row = await _locked_product_notification_outbox(
        db, outbox_id, payload.lease_token
    )
    row.status = "sent"
    row.sent_at = now_utc()
    row.locked_until = None
    row.lease_token = None
    row.last_error = None

    await db.commit()
    return {"status": "sent"}


@router.post("/product-notifications/outbox/{outbox_id}/failed")
async def acknowledge_product_notification_failed(
    outbox_id: uuid.UUID,
    payload: ProductNotificationFailureIn,
    db: DbSession,
):
    row = await _locked_product_notification_outbox(
        db, outbox_id, payload.lease_token
    )

    row.locked_until = None
    row.lease_token = None
    row.last_error = payload.error[:1000]

    if payload.permanent:
        row.status = "failed"
        await db.commit()
        return {"status": "failed", "permanent": True}

    delay_seconds = min(
        1800,
        30 * (2 ** min(max(row.attempts - 1, 0), 10)),
    )
    row.status = "pending"
    row.next_attempt_at = now_utc() + timedelta(seconds=delay_seconds)

    await db.commit()
    return {
        "status": "pending",
        "permanent": False,
        "retry_after_seconds": delay_seconds,
    }




# ------------------------------------------------------------------ customer reward notification outbox
class RewardCustomerNotificationFailureIn(OutboxLeaseIn):
    error: str = "Telegram delivery failed"
    permanent: bool = False


async def _locked_reward_customer_notification(
    db: DbSession,
    outbox_id: uuid.UUID,
    lease_token: uuid.UUID,
) -> RewardCustomerNotificationOutbox:
    row = await db.scalar(
        select(RewardCustomerNotificationOutbox)
        .where(RewardCustomerNotificationOutbox.id == outbox_id)
        .with_for_update()
    )
    now = now_utc()

    if (
        row is None
        or row.lease_token != lease_token
        or row.locked_until is None
        or row.locked_until <= now
        or row.status != "pending"
    ):
        raise HTTPException(
            409,
            "Reward customer notification lease is invalid or expired",
        )

    return row


@router.post("/reward-customer-notifications/outbox/claim")
async def claim_reward_customer_notification_outbox(
    db: DbSession,
    limit: int = 20,
):
    """Claim due customer reward notifications for Telegram delivery."""
    now = now_utc()

    stmt = (
        select(RewardCustomerNotificationOutbox)
        .where(
            RewardCustomerNotificationOutbox.status == "pending",
            RewardCustomerNotificationOutbox.next_attempt_at <= now,
            or_(
                RewardCustomerNotificationOutbox.locked_until.is_(None),
                RewardCustomerNotificationOutbox.locked_until <= now,
            ),
        )
        .order_by(
            RewardCustomerNotificationOutbox.next_attempt_at,
            RewardCustomerNotificationOutbox.created_at,
        )
        .limit(max(1, min(limit, 50)))
        .with_for_update(skip_locked=True)
    )

    rows = (await db.scalars(stmt)).all()
    result = []

    for row in rows:
        token = uuid.uuid4()
        row.lease_token = token
        row.locked_until = now + timedelta(minutes=2)
        row.attempts += 1

        result.append({
            "outbox_id": str(row.id),
            "lease_token": str(token),
            "attempts": row.attempts,
            "event_type": row.event_type,
            "recipient_telegram_id": row.recipient_telegram_id,
            "payload": row.payload,
        })

    await db.commit()
    return result


@router.post("/reward-customer-notifications/outbox/{outbox_id}/sent")
async def acknowledge_reward_customer_notification_sent(
    outbox_id: uuid.UUID,
    payload: OutboxLeaseIn,
    db: DbSession,
):
    row = await _locked_reward_customer_notification(
        db, outbox_id, payload.lease_token
    )
    row.status = "sent"
    row.sent_at = now_utc()
    row.locked_until = None
    row.lease_token = None
    row.last_error = None

    await db.commit()
    return {"status": "sent"}


@router.post("/reward-customer-notifications/outbox/{outbox_id}/failed")
async def acknowledge_reward_customer_notification_failed(
    outbox_id: uuid.UUID,
    payload: RewardCustomerNotificationFailureIn,
    db: DbSession,
):
    row = await _locked_reward_customer_notification(
        db, outbox_id, payload.lease_token
    )

    row.locked_until = None
    row.lease_token = None
    row.last_error = payload.error[:1000]

    if payload.permanent:
        row.status = "failed"
        await db.commit()
        return {"status": "failed", "permanent": True}

    delay_seconds = min(
        1800,
        30 * (2 ** min(max(row.attempts - 1, 0), 10)),
    )
    row.status = "pending"
    row.next_attempt_at = now_utc() + timedelta(seconds=delay_seconds)

    await db.commit()
    return {
        "status": "pending",
        "permanent": False,
        "retry_after_seconds": delay_seconds,
    }


# ------------------------------------------------------------------ customer campaign notification outbox
class CampaignNotificationFailureIn(OutboxLeaseIn):
    error: str = "Telegram delivery failed"
    permanent: bool = False


async def _locked_campaign_notification(
    db: DbSession,
    outbox_id: uuid.UUID,
    lease_token: uuid.UUID,
) -> CampaignNotificationOutbox:
    row = await db.scalar(
        select(CampaignNotificationOutbox)
        .where(CampaignNotificationOutbox.id == outbox_id)
        .with_for_update()
    )
    now = now_utc()

    if (
        row is None
        or row.lease_token != lease_token
        or row.locked_until is None
        or row.locked_until <= now
        or row.status != "pending"
    ):
        raise HTTPException(
            409,
            "Campaign notification lease is invalid or expired",
        )

    return row


@router.post("/campaign-notifications/outbox/claim")
async def claim_campaign_notification_outbox(
    db: DbSession,
    limit: int = 20,
):
    """Claim due announcements only while their campaign remains active."""
    now = now_utc()
    stmt = (
        select(
            CampaignNotificationOutbox,
            CampaignNotificationEvent,
        )
        .join(
            CampaignNotificationEvent,
            CampaignNotificationEvent.id
            == CampaignNotificationOutbox.event_id,
        )
        .join(
            RewardCampaign,
            RewardCampaign.id == CampaignNotificationEvent.campaign_id,
        )
        .where(
            CampaignNotificationOutbox.status == "pending",
            CampaignNotificationOutbox.next_attempt_at <= now,
            CampaignNotificationEvent.scheduled_for <= now,
            RewardCampaign.is_active.is_(True),
            RewardCampaign.starts_at <= now,
            or_(
                RewardCampaign.ends_at.is_(None),
                RewardCampaign.ends_at > now,
            ),
            or_(
                CampaignNotificationOutbox.locked_until.is_(None),
                CampaignNotificationOutbox.locked_until <= now,
            ),
        )
        .order_by(
            CampaignNotificationOutbox.next_attempt_at,
            CampaignNotificationOutbox.created_at,
        )
        .limit(max(1, min(limit, 50)))
        .with_for_update(of=CampaignNotificationOutbox, skip_locked=True)
    )

    rows = (await db.execute(stmt)).all()
    result = []

    for outbox, event in rows:
        token = uuid.uuid4()
        outbox.lease_token = token
        outbox.locked_until = now + timedelta(minutes=2)
        outbox.attempts += 1
        result.append({
            "outbox_id": str(outbox.id),
            "lease_token": str(token),
            "attempts": outbox.attempts,
            "recipient_telegram_id": outbox.recipient_telegram_id,
            "event_type": event.event_type,
            "campaign": event.campaign_snapshot,
        })

    await db.commit()
    return result


@router.post("/campaign-notifications/outbox/{outbox_id}/sent")
async def acknowledge_campaign_notification_sent(
    outbox_id: uuid.UUID,
    payload: OutboxLeaseIn,
    db: DbSession,
):
    row = await _locked_campaign_notification(
        db, outbox_id, payload.lease_token
    )
    row.status = "sent"
    row.sent_at = now_utc()
    row.locked_until = None
    row.lease_token = None
    row.last_error = None

    await db.commit()
    return {"status": "sent"}


@router.post("/campaign-notifications/outbox/{outbox_id}/failed")
async def acknowledge_campaign_notification_failed(
    outbox_id: uuid.UUID,
    payload: CampaignNotificationFailureIn,
    db: DbSession,
):
    row = await _locked_campaign_notification(
        db, outbox_id, payload.lease_token
    )
    row.locked_until = None
    row.lease_token = None
    row.last_error = payload.error[:1000]

    if payload.permanent:
        row.status = "failed"
        await db.commit()
        return {"status": "failed", "permanent": True}

    delay_seconds = min(
        1800,
        30 * (2 ** min(max(row.attempts - 1, 0), 10)),
    )
    row.status = "pending"
    row.next_attempt_at = now_utc() + timedelta(seconds=delay_seconds)

    await db.commit()
    return {
        "status": "pending",
        "permanent": False,
        "retry_after_seconds": delay_seconds,
    }


# ------------------------------------------------------------------ public activity outbox
class PublicActivityFailureIn(OutboxLeaseIn):
    error: str = "Telegram delivery failed"
    permanent: bool = False


async def _locked_public_activity(
    db: DbSession,
    outbox_id: uuid.UUID,
    lease_token: uuid.UUID,
) -> PublicActivityOutbox:
    row = await db.scalar(
        select(PublicActivityOutbox)
        .where(PublicActivityOutbox.id == outbox_id)
        .with_for_update()
    )
    now = now_utc()

    if (
        row is None
        or row.lease_token != lease_token
        or row.locked_until is None
        or row.locked_until <= now
        or row.status != "pending"
    ):
        raise HTTPException(
            409,
            "Public activity lease is invalid or expired",
        )

    return row


@router.post("/public-activity/outbox/claim")
async def claim_public_activity_outbox(
    db: DbSession,
    limit: int = 20,
):
    """Claim due, sanitized public activity announcements."""
    now = now_utc()
    stmt = (
        select(PublicActivityOutbox)
        .where(
            PublicActivityOutbox.status == "pending",
            PublicActivityOutbox.next_attempt_at <= now,
            or_(
                PublicActivityOutbox.locked_until.is_(None),
                PublicActivityOutbox.locked_until <= now,
            ),
        )
        .order_by(
            PublicActivityOutbox.next_attempt_at,
            PublicActivityOutbox.created_at,
        )
        .limit(max(1, min(limit, 50)))
        .with_for_update(skip_locked=True)
    )

    rows = (await db.scalars(stmt)).all()
    result = []

    for row in rows:
        token = uuid.uuid4()
        row.lease_token = token
        row.locked_until = now + timedelta(minutes=2)
        row.attempts += 1
        result.append(
            {
                "outbox_id": str(row.id),
                "lease_token": str(token),
                "attempts": row.attempts,
                "event_type": row.event_type,
                "payload": row.payload,
            }
        )

    await db.commit()
    return result


@router.post("/public-activity/outbox/{outbox_id}/sent")
async def acknowledge_public_activity_sent(
    outbox_id: uuid.UUID,
    payload: OutboxLeaseIn,
    db: DbSession,
):
    row = await _locked_public_activity(
        db, outbox_id, payload.lease_token
    )
    row.status = "sent"
    row.sent_at = now_utc()
    row.locked_until = None
    row.lease_token = None
    row.last_error = None

    await db.commit()
    return {"status": "sent"}


@router.post("/public-activity/outbox/{outbox_id}/failed")
async def acknowledge_public_activity_failed(
    outbox_id: uuid.UUID,
    payload: PublicActivityFailureIn,
    db: DbSession,
):
    row = await _locked_public_activity(
        db, outbox_id, payload.lease_token
    )
    row.locked_until = None
    row.lease_token = None
    row.last_error = payload.error[:1000]

    if payload.permanent:
        row.status = "failed"
        await db.commit()
        return {"status": "failed", "permanent": True}

    delay_seconds = min(
        1800,
        30 * (2 ** min(max(row.attempts - 1, 0), 10)),
    )
    row.status = "pending"
    row.next_attempt_at = now_utc() + timedelta(seconds=delay_seconds)

    await db.commit()
    return {
        "status": "pending",
        "permanent": False,
        "retry_after_seconds": delay_seconds,
    }


# ------------------------------------------------------------------ wallet transaction notification outbox
class WalletTransactionNotificationFailureIn(OutboxLeaseIn):
    error: str = "Telegram delivery failed"
    permanent: bool = False


async def _locked_wallet_transaction_notification(
    db: DbSession,
    outbox_id: uuid.UUID,
    lease_token: uuid.UUID,
) -> WalletTransactionNotificationOutbox:
    row = await db.scalar(
        select(WalletTransactionNotificationOutbox)
        .where(WalletTransactionNotificationOutbox.id == outbox_id)
        .with_for_update()
    )
    now = now_utc()

    if (
        row is None
        or row.lease_token != lease_token
        or row.locked_until is None
        or row.locked_until <= now
        or row.status != "pending"
    ):
        raise HTTPException(
            409,
            "Wallet transaction notification lease is invalid or expired",
        )

    return row


@router.post("/wallet-transaction-notifications/outbox/claim")
async def claim_wallet_transaction_notification_outbox(
    db: DbSession,
    limit: int = 20,
):
    """Claim due wallet ledger notifications for Telegram delivery."""
    now = now_utc()

    stmt = (
        select(
            WalletTransactionNotificationOutbox,
            WalletTransaction,
            WalletAccount,
            Customer,
        )
        .join(
            WalletTransaction,
            WalletTransaction.id
            == WalletTransactionNotificationOutbox.wallet_transaction_id,
        )
        .join(
            WalletAccount,
            WalletAccount.id == WalletTransaction.wallet_account_id,
        )
        .join(Customer, Customer.id == WalletAccount.customer_id)
        .where(
            WalletTransactionNotificationOutbox.status == "pending",
            WalletTransactionNotificationOutbox.next_attempt_at <= now,
            or_(
                WalletTransactionNotificationOutbox.locked_until.is_(None),
                WalletTransactionNotificationOutbox.locked_until <= now,
            ),
        )
        .order_by(
            WalletTransactionNotificationOutbox.next_attempt_at,
            WalletTransactionNotificationOutbox.created_at,
        )
        .limit(max(1, min(limit, 50)))
        .with_for_update(
            skip_locked=True,
            of=WalletTransactionNotificationOutbox,
        )
    )

    rows = (await db.execute(stmt)).all()
    result = []

    for outbox, transaction, account, customer in rows:
        token = uuid.uuid4()
        outbox.lease_token = token
        outbox.locked_until = now + timedelta(minutes=2)
        outbox.attempts += 1

        result.append({
            "outbox_id": str(outbox.id),
            "lease_token": str(token),
            "attempts": outbox.attempts,
            "event_type": outbox.event_type,
            "recipient_telegram_id": outbox.recipient_telegram_id,
            "customer": {
                "full_name": customer.full_name,
                "telegram_id": customer.telegram_id,
            },
            "transaction": {
                "id": str(transaction.id),
                "transaction_type": transaction.transaction_type.value,
                "amount": str(transaction.amount),
                "currency": transaction.currency,
                "balance_after": str(transaction.balance_after),
            },
        })

    await db.commit()
    return result


@router.post("/wallet-transaction-notifications/outbox/{outbox_id}/sent")
async def acknowledge_wallet_transaction_notification_sent(
    outbox_id: uuid.UUID,
    payload: OutboxLeaseIn,
    db: DbSession,
):
    row = await _locked_wallet_transaction_notification(
        db, outbox_id, payload.lease_token
    )
    row.status = "sent"
    row.sent_at = now_utc()
    row.locked_until = None
    row.lease_token = None
    row.last_error = None

    await db.commit()
    return {"status": "sent"}


@router.post("/wallet-transaction-notifications/outbox/{outbox_id}/failed")
async def acknowledge_wallet_transaction_notification_failed(
    outbox_id: uuid.UUID,
    payload: WalletTransactionNotificationFailureIn,
    db: DbSession,
):
    row = await _locked_wallet_transaction_notification(
        db, outbox_id, payload.lease_token
    )

    row.locked_until = None
    row.lease_token = None
    row.last_error = payload.error[:1000]

    if payload.permanent:
        row.status = "failed"
        await db.commit()
        return {"status": "failed", "permanent": True}

    delay_seconds = min(
        1800,
        30 * (2 ** min(max(row.attempts - 1, 0), 10)),
    )
    row.status = "pending"
    row.next_attempt_at = now_utc() + timedelta(seconds=delay_seconds)

    await db.commit()
    return {
        "status": "pending",
        "permanent": False,
        "retry_after_seconds": delay_seconds,
    }


# ------------------------------------------------------------------ wallet deposit notification outbox
class WalletDepositNotificationFailureIn(OutboxLeaseIn):
    error: str = "Telegram delivery failed"
    permanent: bool = False


async def _locked_wallet_deposit_notification(
    db: DbSession,
    outbox_id: uuid.UUID,
    lease_token: uuid.UUID,
) -> WalletDepositNotificationOutbox:
    row = await db.scalar(
        select(WalletDepositNotificationOutbox)
        .where(WalletDepositNotificationOutbox.id == outbox_id)
        .with_for_update()
    )
    now = now_utc()

    if (
        row is None
        or row.lease_token != lease_token
        or row.locked_until is None
        or row.locked_until <= now
        or row.status != "pending"
    ):
        raise HTTPException(409, "Wallet deposit notification lease is invalid or expired")

    return row


@router.post("/wallet-deposit-notifications/outbox/claim")
async def claim_wallet_deposit_notification_outbox(
    db: DbSession,
    limit: int = 20,
):
    """Claim due wallet deposit notifications for Telegram delivery."""
    now = now_utc()

    stmt = (
        select(
            WalletDepositNotificationOutbox,
            WalletDeposit,
            Customer,
        )
        .join(
            WalletDeposit,
            WalletDeposit.id == WalletDepositNotificationOutbox.deposit_id,
        )
        .join(
            Customer,
            Customer.id == WalletDeposit.customer_id,
        )
        .where(
            WalletDepositNotificationOutbox.status == "pending",
            WalletDepositNotificationOutbox.next_attempt_at <= now,
            or_(
                WalletDepositNotificationOutbox.locked_until.is_(None),
                WalletDepositNotificationOutbox.locked_until <= now,
            ),
        )
        .order_by(
            WalletDepositNotificationOutbox.next_attempt_at,
            WalletDepositNotificationOutbox.created_at,
        )
        .limit(max(1, min(limit, 50)))
        .with_for_update(
            skip_locked=True,
            of=WalletDepositNotificationOutbox,
        )
    )

    rows = (await db.execute(stmt)).all()
    result = []

    for outbox, deposit, customer in rows:
        token = uuid.uuid4()
        outbox.lease_token = token
        outbox.locked_until = now + timedelta(minutes=2)
        outbox.attempts += 1

        result.append({
            "outbox_id": str(outbox.id),
            "lease_token": str(token),
            "attempts": outbox.attempts,
            "recipient_type": outbox.recipient_type,
            "recipient_telegram_id": outbox.recipient_telegram_id,
            "event_type": outbox.event_type,
            "deposit": {
                "id": str(deposit.id),
                "amount": str(deposit.amount),
                "currency": deposit.currency,
                "method": deposit.method.value,
                "claimed_reference": deposit.claimed_reference,
                "verification_method": (
                    deposit.verification_method.value
                    if deposit.verification_method
                    else None
                ),
            },
            "customer": {
                "full_name": customer.full_name,
                "telegram_username": customer.telegram_username,
                "telegram_id": customer.telegram_id,
            },
        })

    await db.commit()
    return result


@router.post("/wallet-deposit-notifications/outbox/{outbox_id}/sent")
async def acknowledge_wallet_deposit_notification_sent(
    outbox_id: uuid.UUID,
    payload: OutboxLeaseIn,
    db: DbSession,
):
    row = await _locked_wallet_deposit_notification(
        db, outbox_id, payload.lease_token
    )
    row.status = "sent"
    row.sent_at = now_utc()
    row.locked_until = None
    row.lease_token = None
    row.last_error = None

    await db.commit()
    return {"status": "sent"}


@router.post("/wallet-deposit-notifications/outbox/{outbox_id}/failed")
async def acknowledge_wallet_deposit_notification_failed(
    outbox_id: uuid.UUID,
    payload: WalletDepositNotificationFailureIn,
    db: DbSession,
):
    row = await _locked_wallet_deposit_notification(
        db, outbox_id, payload.lease_token
    )

    row.locked_until = None
    row.lease_token = None
    row.last_error = payload.error[:1000]

    if payload.permanent:
        row.status = "failed"
        await db.commit()
        return {"status": "failed", "permanent": True}

    delay_seconds = min(
        1800,
        30 * (2 ** min(max(row.attempts - 1, 0), 10)),
    )
    row.status = "pending"
    row.next_attempt_at = now_utc() + timedelta(seconds=delay_seconds)

    await db.commit()
    return {
        "status": "pending",
        "permanent": False,
        "retry_after_seconds": delay_seconds,
    }


@router.get(
    "/admin/review-orders/{order_number}",
    response_model=OrderAdminDetail,
)
async def admin_review_order(
    order_number: str,
    admin_telegram_id: int,
    db: DbSession,
):
    """Allow any configured admin to inspect an order whose latest payment needs review."""
    _require_admin(admin_telegram_id)

    order = await db.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.order_number == order_number.strip().upper())
    )
    if order is None:
        raise HTTPException(404, "Order not found")

    latest_payment = await db.scalar(
        select(Payment)
        .where(Payment.order_id == order.id)
        .order_by(Payment.created_at.desc())
        .limit(1)
    )

    if latest_payment is None or latest_payment.status != PaymentStatus.NEEDS_REVIEW:
        raise HTTPException(404, "Order has no payment awaiting review")

    return await _admin_detail(db, order)
