from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DbSession, require_bot
from app.models import Customer, OrderStatus, Payment, ReceivingAccount
from app.schemas.order import (
    CustomerOut,
    CustomerUpsert,
    OrderCreate,
    OrderCreated,
    OrderOut,
    PaymentClaimIn,
    PaymentClaimResult,
    PaymentPublic,
    ReceivingAccountPublic,
)
from app.services.orders import (
    create_order,
    expire_if_due,
    get_customer_order,
    load_order,
    lock_row,
)
from app.services.payments import submit_claim

router = APIRouter(prefix="/bot", tags=["bot (Telegram)"], dependencies=[Depends(require_bot)])


async def _customer(db, telegram_id: int) -> Customer:
    customer = await db.scalar(select(Customer).where(Customer.telegram_id == telegram_id))
    if customer is None:
        raise HTTPException(404, "Customer not registered")
    if customer.is_blocked:
        raise HTTPException(403, "Customer is blocked")
    return customer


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
    order = await lock_row(db, type(order), order.id)
    expire_if_due(order)
    if order.status != OrderStatus.PENDING_PAYMENT:
        raise HTTPException(409, f"An order that is {order.status.value} cannot be cancelled here")
    order.status = OrderStatus.CANCELLED
    await db.commit()
    return await load_order(db, order.id)