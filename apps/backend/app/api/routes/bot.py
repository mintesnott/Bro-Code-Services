import hashlib
from datetime import UTC, datetime, timedelta
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.api.deps import DbSession, require_bot
from app.core.config import settings
from app.models import AdminNotificationOutbox, Customer, Order, OrderAssignment, OrderStatus, Payment, PaymentMethod, PaymentStatus, ReceivingAccount
from app.models.admin_user import AdminUser
from app.models.telegram_link_token import TelegramLinkToken
from app.schemas.order import (
    ActiveOrderOut, BotInfo, BotProfile, CustomerOut, CustomerUpsert, OrderCreate, OrderCreated, OrderOut,
    PaymentClaimIn, PaymentClaimResult, PaymentPublic, ReceivingAccountPublic,
)
from app.schemas.payment import OrderAdminDetail, PaymentAdminOut
from app.services.orders import (
    ALLOWED_TRANSITIONS, create_order, expire_if_due, expire_stale_orders, get_customer_order, load_order,
    lock_row, now_utc,
)
from app.services.payments import submit_claim
from app.services.admin_assignments import configured_admin_ids
from app.services.sms_parser import account_tail, extract_reference

router = APIRouter(prefix="/bot", tags=["bot (Telegram)"], dependencies=[Depends(require_bot)])

LIVE_STATUSES = (
    OrderStatus.PENDING_PAYMENT, OrderStatus.PAYMENT_SUBMITTED, OrderStatus.PAID, OrderStatus.PROCESSING,
)
DONE_STATUSES = (OrderStatus.COMPLETED, OrderStatus.CANCELLED, OrderStatus.EXPIRED, OrderStatus.REFUNDED)


async def _customer(db, telegram_id: int) -> Customer:
    customer = await db.scalar(select(Customer).where(Customer.telegram_id == telegram_id))
    if customer is None:
        raise HTTPException(404, "Customer not registered")
    if customer.is_blocked:
        raise HTTPException(403, "Customer is blocked")
    return customer


def _resolve_reference(payload: PaymentClaimIn) -> PaymentClaimIn:
    """Turn pasted text into a reference. Bank transfers may instead identify themselves by account + name."""
    if payload.reference or not (payload.pasted_text or "").strip():
        return payload
    found = extract_reference(payload.pasted_text)
    if found:
        return payload.model_copy(update={"reference": found})
    has_identity = bool(account_tail(payload.payer_account)) and bool((payload.payer_name or "").strip())
    if payload.method == PaymentMethod.BANK_TRANSFER and has_identity:
        return payload
    raise HTTPException(
        422, detail={"code": "reference_not_found", "message": "No transaction number was found in that text"}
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


# ------------------------------------------------------------------ customers
@router.put("/customers", response_model=CustomerOut)
async def upsert_customer(payload: CustomerUpsert, db: DbSession):
    customer = await db.scalar(select(Customer).where(Customer.telegram_id == payload.telegram_id))
    if customer is None:
        customer = Customer(
            telegram_id=payload.telegram_id, full_name=payload.full_name,
            telegram_username=payload.telegram_username, phone=payload.phone,
        )
        db.add(customer)
    else:
        customer.full_name = payload.full_name
        customer.telegram_username = payload.telegram_username
        if payload.phone:
            customer.phone = payload.phone
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "Customer data conflicts with an existing record (phone or Telegram id)")
    await db.refresh(customer)
    return customer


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
        telegram_id=telegram_id,
        member_since=customer.created_at,
        orders_total=sum(counts.values()),
        orders_completed=counts.get(OrderStatus.COMPLETED, 0),
    )


# ------------------------------------------------------------------ orders
@router.post("/orders", response_model=OrderCreated, status_code=201)
async def place_order(payload: OrderCreate, db: DbSession):
    customer = await _customer(db, payload.telegram_id)
    order = await create_order(db, customer, payload)
    accounts = (await db.scalars(
        select(ReceivingAccount).where(ReceivingAccount.is_active.is_(True))
    )).all()
    return OrderCreated(
        **OrderOut.model_validate(order).model_dump(),
        payment_accounts=[ReceivingAccountPublic.model_validate(a) for a in accounts],
    )


@router.get("/orders", response_model=list[OrderOut])
async def my_orders(telegram_id: int, db: DbSession, limit: int = 10):
    customer = await _customer(db, telegram_id)
    await expire_stale_orders(db)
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
    expire_if_due(order)
    await db.commit()
    return order


@router.post("/orders/{order_number}/payment", response_model=PaymentClaimResult, status_code=201)
async def submit_payment(order_number: str, payload: PaymentClaimIn, db: DbSession):
    await _customer(db, payload.telegram_id)
    order = await get_customer_order(db, order_number, payload.telegram_id)
    payload = _resolve_reference(payload)
    payment = await submit_claim(db, order, payload)
    order = await load_order(db, order.id)
    return PaymentClaimResult(payment=PaymentPublic.model_validate(payment), order_status=order.status)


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
    expire_if_due(order)
    if order.status != OrderStatus.PENDING_PAYMENT:
        raise HTTPException(409, f"An order that is {order.status.value} cannot be cancelled here")
    order.status = OrderStatus.CANCELLED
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

    order.status = payload.status

    if payload.status == OrderStatus.COMPLETED:
        assignment.fulfilled_by_telegram_id = admin_telegram_id
        assignment.fulfilled_at = now_utc()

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
