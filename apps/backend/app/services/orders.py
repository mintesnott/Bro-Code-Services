import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from bro_code_shared.phone_validation import phone_input_kind, valid_ethiopian_phone
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.models import (
    Customer,
    Order,
    OrderItem,
    OrderStatus,
    Payment,
    PaymentStatus,
    Product,
)
from app.models.rewards import (
    CampaignType,
    RewardCampaign,
    RewardClaim,
    RewardClaimStatus,
    RewardType,
)
from app.schemas.order import OrderCreate
from app.services.catalog import category_chain_active
from app.services.public_activity import enqueue_public_activity

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I confusion

# PAID is deliberately absent as a target: an order only becomes PAID through payment verification.
ALLOWED_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.PENDING_PAYMENT: {OrderStatus.CANCELLED},
    OrderStatus.PAYMENT_SUBMITTED: {OrderStatus.CANCELLED},
    OrderStatus.PAID: {OrderStatus.PROCESSING, OrderStatus.COMPLETED, OrderStatus.REFUNDED},
    OrderStatus.PROCESSING: {OrderStatus.COMPLETED, OrderStatus.REFUNDED},
    OrderStatus.COMPLETED: {OrderStatus.REFUNDED},
    OrderStatus.CANCELLED: set(),
    OrderStatus.EXPIRED: {OrderStatus.CANCELLED},
    OrderStatus.REFUNDED: set(),
}


def now_utc() -> datetime:
    return datetime.now(UTC)


async def lock_row(db: AsyncSession, model, row_id: uuid.UUID):
    """SELECT ... FOR UPDATE with fresh data. Lock order everywhere: payment -> bank tx -> order."""
    return await db.scalar(
        select(model)
        .where(model.id == row_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


async def expire_if_due(
    db: AsyncSession,
    order: Order,
    *,
    now: datetime | None = None,
) -> None:
    """Expire only overdue orders that have never received a payment claim."""
    now = now or now_utc()

    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Expiry timestamp must be timezone-aware.")

    if (
        order.status not in (
            OrderStatus.PENDING_PAYMENT,
            OrderStatus.PAYMENT_SUBMITTED,
        )
        or order.expires_at > now
    ):
        return

    payment_exists = await db.scalar(
        select(Payment.id)
        .where(Payment.order_id == order.id)
        .limit(1)
    )
    if payment_exists is not None:
        return

    from app.services.inventory import release_order_inventory
    from app.services.rewards import release_order_discount

    order.status = OrderStatus.EXPIRED
    await release_order_inventory(db, order)
    await release_order_discount(db, order)


async def expire_stale_orders(
    db: AsyncSession,
    *,
    now: datetime | None = None,
    limit: int = 100,
) -> int:
    """Expire a bounded batch of overdue orders without committing.

    The caller owns the transaction and must commit or roll it back.
    Orders with payment records remain protected for late-payment recovery.
    """
    now = now or now_utc()

    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Expiry timestamp must be timezone-aware.")

    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("Expiry batch limit must be a positive integer.")

    result = await db.scalars(
        select(Order)
        .where(
            Order.status.in_(
                (OrderStatus.PENDING_PAYMENT, OrderStatus.PAYMENT_SUBMITTED)
            ),
            Order.expires_at <= now,
            ~select(Payment.id)
            .where(Payment.order_id == Order.id)
            .exists(),
        )
        .order_by(Order.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    orders = list(result)
    expired_count = 0

    for order in orders:
        await expire_if_due(db, order, now=now)
        if order.status == OrderStatus.EXPIRED:
            expired_count += 1

    return expired_count


async def load_order(db: AsyncSession, order_id: uuid.UUID) -> Order:
    return await db.scalar(
        select(Order)
        .options(selectinload(Order.items))
        .where(Order.id == order_id)
        .execution_options(populate_existing=True)
    )


async def get_customer_order(db: AsyncSession, order_number: str, telegram_id: int) -> Order:
    order = await db.scalar(
        select(Order)
        .join(Customer, Customer.id == Order.customer_id)
        .options(selectinload(Order.items))
        .where(Order.order_number == order_number.strip().upper(), Customer.telegram_id == telegram_id)
    )
    if order is None:
        raise HTTPException(404, "Order not found")
    return order


def _reward_unavailable(status_code: int, message: str) -> HTTPException:
    return HTTPException(
        status_code,
        detail={"code": "reward_unavailable", "message": message},
    )


async def calculate_reward_discount(
    db: AsyncSession,
    customer: Customer,
    raw_code: str,
    currency: str,
    items: list,
    *,
    lock: bool = False,
) -> tuple[RewardClaim, Decimal, Decimal]:
    """Validate a discount claim and calculate its discount without mutating it.

    Cart preview calls this without locks. Checkout calls it with locks and
    attaches the returned claim to the newly-created order afterward.
    """
    product_ids = {
        item.product_id
        for item in items
        if getattr(item, "product_id", None) is not None
    }
    pricing_modes = {}
    if product_ids:
        pricing_modes = dict(
            (
                await db.execute(
                    select(Product.id, Product.pricing_mode).where(
                        Product.id.in_(product_ids)
                    )
                )
            ).all()
        )

    if not raw_code.strip():
        raise _reward_unavailable(422, "Reward code cannot be blank.")

    code_hash = hashlib.sha256(raw_code.strip().encode("utf-8")).hexdigest()

    # Read the claim first to identify its campaign. When locking, preserve
    # the established campaign-then-claim lock order.
    claim_preview = await db.scalar(
        select(RewardClaim).where(RewardClaim.code_hash == code_hash)
    )
    if claim_preview is None:
        raise _reward_unavailable(422, "Invalid or unavailable reward code.")

    campaign_query = select(RewardCampaign).where(
        RewardCampaign.id == claim_preview.campaign_id
    )
    if lock:
        campaign_query = campaign_query.with_for_update()

    campaign = await db.scalar(
        campaign_query.execution_options(populate_existing=True)
    )
    if campaign is None:
        raise _reward_unavailable(422, "Invalid or unavailable reward code.")

    claim_query = select(RewardClaim).where(
        RewardClaim.id == claim_preview.id,
        RewardClaim.code_hash == code_hash,
    )
    if lock:
        claim_query = claim_query.with_for_update()

    reward_claim = await db.scalar(
        claim_query.execution_options(populate_existing=True)
    )

    now = now_utc()
    if (
        reward_claim is None
        or reward_claim.customer_id != customer.id
        or reward_claim.status not in (
            RewardClaimStatus.RESERVED,
            RewardClaimStatus.APPROVED,
        )
        or reward_claim.order_id is not None
        or (
            reward_claim.expires_at is not None
            and reward_claim.expires_at <= now
        )
        or campaign.campaign_type != CampaignType.DISCOUNT
        or campaign.reward_type not in (
            RewardType.PERCENTAGE,
            RewardType.FIXED_AMOUNT,
        )
        or not campaign.is_active
        or campaign.starts_at > now
        or (campaign.ends_at is not None and campaign.ends_at <= now)
    ):
        raise _reward_unavailable(422, "Invalid or unavailable reward code.")

    if campaign.currency != currency:
        raise _reward_unavailable(
            422,
            "This reward code cannot be used with the currency of this order.",
        )

    eligible_product_ids = set(campaign.eligible_product_ids)
    eligible_subtotal = sum(
        (
            (
                item.unit_price
                if hasattr(item, "unit_price")
                else item.product.price
            ) * item.quantity
            for item in items
            if (
                pricing_modes.get(item.product_id) != "usdt"
                and (
                    not eligible_product_ids
                    or item.product_id in eligible_product_ids
                )
            )
        ),
        Decimal("0.00"),
    )

    if eligible_subtotal <= 0:
        raise _reward_unavailable(
            422, "This reward does not apply to any products in your order."
        )

    if (
        campaign.minimum_purchase_amount is not None
        and eligible_subtotal < campaign.minimum_purchase_amount
    ):
        raise _reward_unavailable(
            422,
            f"This reward requires a minimum purchase of "
            f"{campaign.minimum_purchase_amount} {campaign.currency}.",
        )

    if campaign.minimum_paid_orders > 0:
        paid_order_count = await db.scalar(
            select(func.count(func.distinct(Order.id)))
            .join(Payment, Payment.order_id == Order.id)
            .where(
                Order.customer_id == customer.id,
                Payment.status == PaymentStatus.VERIFIED,
            )
        )
        if paid_order_count < campaign.minimum_paid_orders:
            raise _reward_unavailable(
                422,
                "You do not yet meet the previous-purchase requirement for this reward.",
            )

    if campaign.reward_type == RewardType.PERCENTAGE:
        discount = (
            eligible_subtotal * campaign.reward_value / Decimal(100)
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        if campaign.max_discount_amount is not None:
            discount = min(discount, campaign.max_discount_amount)
    else:
        discount = min(campaign.reward_value, eligible_subtotal)

    discount = min(discount, eligible_subtotal)

    if discount <= 0 or reward_claim.reserved_cost < discount:
        raise _reward_unavailable(
            409,
            "The reward reservation cannot cover this discount.",
        )

    return reward_claim, eligible_subtotal, discount


async def create_order(db: AsyncSession, customer: Customer, payload: OrderCreate) -> Order:
    ids = {line.product_id for line in payload.items}
    products = {
        p.id: p
        for p in (
            await db.scalars(
                select(Product)
                .where(Product.id.in_(ids))
                .order_by(Product.id)
                .with_for_update()
            )
        ).all()
    }

    items: list[OrderItem] = []
    total = Decimal(0)
    currency: str | None = None

    for line in payload.items:
        product = products.get(line.product_id)
        if (
            product is None
            or not product.is_active
            or not await category_chain_active(db, product.category_id)
        ):
            raise HTTPException(422, f"Product {line.product_id} is not available")

        currency = currency or product.currency
        if product.currency != currency:
            raise HTTPException(422, "All items in one order must use the same currency")

        # Keep only the fields the admin declared, and enforce the required ones.
        customer_input: dict[str, str] = {}
        for field in product.input_fields or []:
            key = field["key"]
            value = (line.customer_input.get(key) or "").strip()
            label = field.get("label", key)
            if field.get("required", True) and not value:
                raise HTTPException(422, f"'{label}' is required for {product.name}")
            if value:
                kind = phone_input_kind(key, field.get("type"))
                if kind and not valid_ethiopian_phone(value, kind):
                    raise HTTPException(
                        422,
                        f"'{label}' must be a valid Ethiopian phone number",
                    )
                customer_input[key] = value

        if line.is_gift:
            recipient = line.recipient_data or {}
            normalized_recipient = {
                key.strip(): value.strip()
                for key, value in recipient.items()
                if isinstance(key, str)
                and key.strip()
                and isinstance(value, str)
                and value.strip()
            }
            if not normalized_recipient:
                raise HTTPException(422, "Gift recipient details cannot be empty")
        else:
            if line.recipient_data is not None:
                raise HTTPException(
                    422, "Recipient details are only allowed for gift items"
                )
            normalized_recipient = None

        item_usdt_amount = None
        item_usdt_rate = None
        item_payable_etb = None

        if product.pricing_mode == "usdt":
            if product.currency != "ETB":
                raise HTTPException(422, "USDT products must use ETB.")
            if product.usdt_rate is None or Decimal(product.usdt_rate) <= 0:
                raise HTTPException(422, "The USDT product rate is invalid.")
            if line.usdt_amount is None:
                raise HTTPException(422, "Enter a USDT amount of at least 1.")
            if line.quantity != 1:
                raise HTTPException(422, "USDT products must have a quantity of one.")
            if line.face_value is not None:
                raise HTTPException(422, "Face value is not supported for USDT products.")
            if line.is_gift:
                raise HTTPException(422, "USDT products cannot be ordered as gifts.")

            item_usdt_amount = Decimal(line.usdt_amount)
            if item_usdt_amount < Decimal(1):
                raise HTTPException(422, "The minimum USDT purchase is 1 USDT.")
            if item_usdt_amount != item_usdt_amount.quantize(Decimal("0.000001")):
                raise HTTPException(
                    422, "USDT amount supports up to 6 decimal places."
                )

            item_usdt_rate = Decimal(product.usdt_rate)
            item_payable_etb = (
                item_usdt_amount * item_usdt_rate
            ).to_integral_value(rounding=ROUND_CEILING)

            unit_price = item_payable_etb
            quantity = 1
            discount_snapshot = None
            buying_cost_snapshot = None
            item_face_value = None

        elif product.pricing_mode == "mobile_card":
            if line.usdt_amount is not None:
                raise HTTPException(422, "USDT amount is only supported for USDT products.")
            if product.currency != "ETB":
                raise HTTPException(422, "Mobile Cards must use ETB")
            if line.face_value is None:
                raise HTTPException(422, "Enter a Mobile Card face value of at least 50 ETB")
            if line.quantity != 1:
                raise HTTPException(422, "Mobile Cards must have a quantity of one")
            if line.is_gift:
                raise HTTPException(422, "Mobile Cards cannot be ordered as gifts")

            face_value = Decimal(line.face_value)
            discount_percent = Decimal(product.discount_percent)
            selling_price = (
                face_value * (Decimal(1) - discount_percent / Decimal(100))
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            buying_cost = (
                selling_price * Decimal("0.80")
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

            if selling_price <= 0:
                raise HTTPException(422, "The Mobile Card selling price must be positive")

            unit_price = selling_price
            quantity = 1
            discount_snapshot = discount_percent
            buying_cost_snapshot = buying_cost
            item_face_value = line.face_value
        else:
            if line.face_value is not None:
                raise HTTPException(422, "Face value is only supported for Mobile Cards")
            if line.usdt_amount is not None:
                raise HTTPException(422, "USDT amount is only supported for USDT products")
            if product.price is None:
                raise HTTPException(422, "The product price is not configured.")

            unit_price = product.price
            quantity = line.quantity
            discount_snapshot = None
            buying_cost_snapshot = None
            item_face_value = None

        items.append(OrderItem(
            product_id=product.id,
            product_name=product.name,   # snapshots: later catalog edits can't change this order
            unit_price=unit_price,
            quantity=quantity,
            face_value=item_face_value,
            usdt_amount=item_usdt_amount,
            usdt_rate_snapshot=item_usdt_rate,
            payable_etb_snapshot=item_payable_etb,
            discount_percent_snapshot=discount_snapshot,
            buying_cost_snapshot=buying_cost_snapshot,
            customer_input=customer_input or None,
            is_gift=line.is_gift,
            recipient_snapshot=normalized_recipient,
        ))
        total += unit_price * quantity

    subtotal = total
    discount = Decimal("0.00")
    reward_claim = None

    if payload.reward_code is not None:
        reward_claim, _eligible_subtotal, discount = (
            await calculate_reward_discount(
                db,
                customer,
                payload.reward_code,
                currency,
                items,
                lock=True,
            )
        )

    final_total = subtotal - discount

    for _ in range(5):
        number = "BC-" + "".join(secrets.choice(_ALPHABET) for _ in range(8))
        if not await db.scalar(select(Order.id).where(Order.order_number == number)):
            break
    else:
        raise HTTPException(500, "Could not generate an order number, please retry")

    order = Order(
        order_number=number,
        customer_id=customer.id,
        subtotal_amount=subtotal,
        discount_amount=discount,
        total_amount=final_total,
        currency=currency,
        notes=payload.notes,
        expires_at=now_utc() + timedelta(minutes=settings.ORDER_EXPIRY_MINUTES),
        items=items,
    )
    db.add(order)
    await db.flush()

    from app.services.inventory import reserve_order_inventory

    await reserve_order_inventory(db, order)

    if reward_claim is not None:
        reward_claim.order_id = order.id

    await enqueue_public_activity(
        db,
        f"order_created:{order.id}",
        "order_created",
        order_number=order.order_number,
        product_names=[item.product_name for item in order.items],
        amount=order.total_amount,
        currency=order.currency,
    )

    return await load_order(db, order.id)
