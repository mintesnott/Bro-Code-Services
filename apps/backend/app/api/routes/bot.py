from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.api.deps import DbSession, require_bot
from app.core.config import settings
from app.models import Customer, Order, OrderStatus, Payment, PaymentMethod, ReceivingAccount
from app.schemas.order import (
    ActiveOrderOut, BotInfo, CustomerOut, CustomerUpsert, OrderCreate, OrderCreated, OrderOut,
    PaymentClaimIn, PaymentClaimResult, PaymentPublic, ReceivingAccountPublic,
)
from app.services.orders import (
    create_order, expire_if_due, expire_stale_orders, get_customer_order, load_order, lock_row, now_utc,
)
from app.services.payments import submit_claim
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
