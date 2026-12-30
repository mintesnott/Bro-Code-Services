import re
import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models import FulfillmentStatus, OrderStatus, PaymentMethod, PaymentStatus


class CustomerUpsert(BaseModel):
    telegram_id: int
    full_name: str = Field(min_length=1, max_length=150)
    telegram_username: str | None = Field(default=None, max_length=64)
    phone: str | None = Field(default=None, max_length=20)
    referral_code: str | None = Field(default=None, max_length=64)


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
    face_value: int | None = Field(default=None, ge=50)
    usdt_amount: Decimal | None = Field(
        default=None, ge=1, max_digits=18, decimal_places=6
    )
    customer_input: dict[str, str] = Field(default_factory=dict)
    is_gift: bool = False
    recipient_data: dict[str, str] | None = None
    saved_recipient_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _validate_gift_recipient(self):
        has_data = self.recipient_data is not None
        has_saved_id = self.saved_recipient_id is not None
        if has_data and not self.recipient_data:
            raise ValueError("recipient_data cannot be empty")
        if self.is_gift and has_data == has_saved_id:
            raise ValueError(
                "A gift requires either recipient_data or saved_recipient_id"
            )
        if not self.is_gift and (has_data or has_saved_id):
            raise ValueError("Recipient details are only allowed for gift items")
        if self.usdt_amount is not None and (
            self.quantity != 1 or self.face_value is not None or self.is_gift
        ):
            raise ValueError("USDT items require quantity 1 and cannot be face-value or gift items")
        return self


class OrderCreate(BaseModel):
    telegram_id: int
    items: list[OrderItemIn] = Field(min_length=1, max_length=20)
    notes: str | None = Field(default=None, max_length=500)
    reward_code: str | None = Field(default=None, min_length=1, max_length=128)


class OrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID | None
    product_name: str
    unit_price: Decimal
    quantity: int
    face_value: int | None = None
    usdt_amount: Decimal | None = None
    usdt_rate_snapshot: Decimal | None = None
    payable_etb_snapshot: Decimal | None = None
    discount_percent_snapshot: Decimal | None = None
    customer_input: dict | None
    is_gift: bool
    recipient_snapshot: dict | None
    fulfillment_status: FulfillmentStatus


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_number: str
    customer_id: uuid.UUID
    status: OrderStatus
    subtotal_amount: Decimal
    discount_amount: Decimal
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


class CartCheckoutIn(BaseModel):
    telegram_id: int
    reward_code: str | None = Field(default=None, min_length=1, max_length=128)


class CartRewardPreviewIn(BaseModel):
    telegram_id: int
    reward_code: str = Field(min_length=1, max_length=128)


class OrderRewardPreviewIn(BaseModel):
    telegram_id: int
    items: list[OrderItemIn] = Field(min_length=1, max_length=20)
    reward_code: str = Field(min_length=1, max_length=128)


class RewardPreviewOut(BaseModel):
    is_valid: bool
    message: str | None = None
    subtotal_amount: Decimal
    eligible_subtotal_amount: Decimal
    discount_amount: Decimal
    total_amount: Decimal
    currency: str
    provisional: bool = True


class CartItemAddIn(BaseModel):
    product_id: uuid.UUID
    quantity: int = Field(default=1, ge=1, le=20)
    face_value: int | None = Field(default=None, ge=50)
    usdt_amount: Decimal | None = Field(
        default=None, ge=1, max_digits=18, decimal_places=6
    )
    customer_input: dict[str, str] = Field(default_factory=dict)
    is_gift: bool = False
    recipient_data: dict[str, str] | None = None
    saved_recipient_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _validate_gift_recipient(self):
        has_data = self.recipient_data is not None
        has_saved_id = self.saved_recipient_id is not None
        if has_data and not self.recipient_data:
            raise ValueError("recipient_data cannot be empty")
        if self.is_gift and has_data == has_saved_id:
            raise ValueError(
                "A gift requires either recipient_data or saved_recipient_id"
            )
        if not self.is_gift and (has_data or has_saved_id):
            raise ValueError("Recipient details are only allowed for gift items")
        if self.usdt_amount is not None and (
            self.quantity != 1 or self.face_value is not None or self.is_gift
        ):
            raise ValueError("USDT items require quantity 1 and cannot be face-value or gift items")
        return self


class CartItemUpdateIn(BaseModel):
    quantity: int | None = Field(default=None, ge=1, le=20)
    face_value: int | None = Field(default=None, ge=50)
    usdt_amount: Decimal | None = Field(
        default=None, ge=1, max_digits=18, decimal_places=6
    )
    customer_input: dict[str, str] | None = None
    is_gift: bool | None = None
    recipient_data: dict[str, str] | None = None
    saved_recipient_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _requires_an_update(self):
        if all(value is None for value in (
            self.quantity,
            self.face_value,
            self.usdt_amount,
            self.customer_input,
            self.is_gift,
            self.recipient_data,
            self.saved_recipient_id,
        )):
            raise ValueError("Provide at least one cart item field to update")
        if self.recipient_data is not None and not self.recipient_data:
            raise ValueError("recipient_data cannot be empty")
        if self.recipient_data is not None and self.saved_recipient_id is not None:
            raise ValueError("Provide recipient_data or saved_recipient_id, not both")
        return self


class CartItemOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    pricing_mode: str = "fixed"
    unit_price: Decimal
    face_value: int | None = None
    usdt_amount: Decimal | None = None
    usdt_rate: Decimal | None = None
    payable_etb: Decimal | None = None
    discount_percent: Decimal | None = None
    currency: str
    quantity: int
    customer_input: dict[str, str]
    is_gift: bool
    recipient_data: dict[str, str] | None
    input_fields: list[dict]
    stock_quantity: Decimal | None
    available_quantity: Decimal | None


class CartOut(BaseModel):
    id: uuid.UUID
    items: list[CartItemOut]
    subtotal_amount: Decimal
    currency: str | None
    updated_at: datetime


class SavedRecipientCreate(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    recipient_data: dict[str, str] = Field(min_length=1)


class SavedRecipientUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=80)
    recipient_data: dict[str, str] | None = None

    @model_validator(mode="after")
    def _requires_an_update(self):
        if self.label is None and self.recipient_data is None:
            raise ValueError("Provide label or recipient_data to update")
        return self


class SavedRecipientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    label: str
    recipient_data: dict[str, str]
    created_at: datetime
    updated_at: datetime


class PaymentClaimIn(BaseModel):
    telegram_id: int
    method: PaymentMethod
    # A transaction id or a pasted receipt link. Optional ONLY for bank transfers, whose SMS
    # carries no id: then the sender's account number and name identify the payment instead.
    reference: str | None = Field(default=None, min_length=4, max_length=500)
    receiving_account_id: uuid.UUID | None = None
    payer_name: str | None = Field(default=None, max_length=150)
    payer_phone: str | None = Field(default=None, max_length=20)
    payer_account: str | None = Field(default=None, max_length=50)
    proof_url: str | None = Field(default=None, max_length=500)
    # Text the customer pasted (their bank SMS, a receipt link, or just the id). The server
    # extracts the reference from it; it is not stored.
    pasted_text: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _needs_identification(self):
        if self.method == PaymentMethod.WALLET:
            raise ValueError("Use the wallet payment endpoint for wallet payments")
        if self.reference is None and not (self.pasted_text or "").strip():
            if self.method != PaymentMethod.BANK_TRANSFER:
                raise ValueError("A transaction reference is required for this payment method")
            digits = re.sub(r"\D", "", self.payer_account or "")
            if len(digits) < 4 or not (self.payer_name or "").strip():
                raise ValueError("Provide a transaction reference, or the sender's account number and name")
        return self


class PaymentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    method: PaymentMethod
    status: PaymentStatus
    amount: Decimal
    currency: str
    claimed_reference: str | None
    created_at: datetime


class PaymentClaimResult(BaseModel):
    payment: PaymentPublic
    order_status: OrderStatus


class ActiveOrderOut(BaseModel):
    """Compact status line per order, polled by the Telegram bot to notify customers of changes."""
    order_number: str
    telegram_id: int
    status: OrderStatus
    payment_status: PaymentStatus | None


class BotInfo(BaseModel):
    auto_verify_max_amount: Decimal
    order_expiry_minutes: int


class CustomerCryptoAddressesUpdate(BaseModel):
    telegram_id: int
    bep20_address: str | None = Field(default=None, max_length=42)
    polygon_address: str | None = Field(default=None, max_length=42)

    @model_validator(mode="after")
    def validate_evm_addresses(self):
        for field_name in ("bep20_address", "polygon_address"):
            address = getattr(self, field_name)
            if address is not None and not re.fullmatch(r"0x[a-fA-F0-9]{40}", address):
                raise ValueError(f"{field_name} must be a 42-character EVM address")
        return self


class BotProfile(BaseModel):
    full_name: str
    telegram_username: str | None
    phone: str | None
    bep20_address: str | None = None
    polygon_address: str | None = None
    telegram_id: int
    member_since: datetime
    orders_total: int
    orders_completed: int
