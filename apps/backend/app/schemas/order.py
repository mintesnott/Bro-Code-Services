import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models import OrderStatus, PaymentMethod, PaymentStatus


class CustomerUpsert(BaseModel):
    telegram_id: int
    full_name: str = Field(min_length=1, max_length=150)
    telegram_username: str | None = Field(default=None, max_length=64)
    phone: str | None = Field(default=None, max_length=20)


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    telegram_id: int | None
    full_name: str
    telegram_username: str | None
    phone: str | None
    is_blocked: bool


class OrderItemIn(BaseModel):
    product_id: uuid.UUID
    quantity: int = Field(default=1, ge=1, le=20)
    customer_input: dict[str, str] = Field(default_factory=dict)


class OrderCreate(BaseModel):
    telegram_id: int
    items: list[OrderItemIn] = Field(min_length=1, max_length=20)
    notes: str | None = Field(default=None, max_length=500)


class OrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID | None
    product_name: str
    unit_price: Decimal
    quantity: int
    customer_input: dict | None


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_number: str
    customer_id: uuid.UUID
    status: OrderStatus
    total_amount: Decimal
    currency: str
    notes: str | None
    expires_at: datetime
    created_at: datetime
    items: list[OrderItemOut]


class ReceivingAccountPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    method: PaymentMethod
    label: str
    account_name: str
    account_number: str
    instructions: str | None


class OrderCreated(OrderOut):
    payment_accounts: list[ReceivingAccountPublic]


class PaymentClaimIn(BaseModel):
    telegram_id: int
    method: PaymentMethod
    reference: str = Field(min_length=4, max_length=100)
    receiving_account_id: uuid.UUID | None = None
    payer_name: str | None = Field(default=None, max_length=150)
    payer_phone: str | None = Field(default=None, max_length=20)
    proof_url: str | None = Field(default=None, max_length=500)
    receiving_account_id: uuid.UUID | None = None  # the account from the payment instructions the customer paid


class PaymentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    method: PaymentMethod
    status: PaymentStatus
    amount: Decimal
    currency: str
    claimed_reference: str
    created_at: datetime


class PaymentClaimResult(BaseModel):
    payment: PaymentPublic
    order_status: OrderStatus