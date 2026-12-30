import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from app.models import (
    BankTransactionStatus,
    MessageStatus,
    PaymentMethod,
    PaymentStatus,
    VerificationMethod,
)
from app.models.rewards import CampaignType, RewardClaimStatus, RewardType
from app.schemas.order import (
    CustomerOut,
    OrderItemOut,
    OrderOut,
    ReceivingAccountPublic,
)


# ----- receiving accounts -----
class ReceivingAccountCreate(BaseModel):
    method: PaymentMethod

    @field_validator("method")
    @classmethod
    def _receiving_account_must_be_bank_method(cls, value):
        if value == PaymentMethod.WALLET:
            raise ValueError("Wallet is not a receiving-account payment method")
        return value
    label: str = Field(min_length=1, max_length=100)
    account_name: str = Field(min_length=1, max_length=150)
    account_number: str = Field(min_length=1, max_length=50)
    instructions: str | None = None
    is_active: bool = True


class ReceivingAccountUpdate(BaseModel):
    label: str | None = Field(default=None, max_length=100)
    account_name: str | None = Field(default=None, max_length=150)
    account_number: str | None = Field(default=None, max_length=50)
    instructions: str | None = None
    is_active: bool | None = None


class ReceivingAccountOut(ReceivingAccountPublic):
    is_active: bool


# ----- devices -----
class DeviceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    receiving_account_id: uuid.UUID | None = None


class DeviceUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    receiving_account_id: uuid.UUID | None = None
    is_active: bool | None = None


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    receiving_account_id: uuid.UUID | None
    is_active: bool
    last_seen_at: datetime | None


class DeviceCreated(DeviceOut):
    api_key: str  # shown exactly once


# ----- bank transactions -----
class BankTransactionIn(BaseModel):
    method: PaymentMethod

    @field_validator("method")
    @classmethod
    def _bank_transaction_must_be_external_method(cls, value):
        if value == PaymentMethod.WALLET:
            raise ValueError("Wallet payments do not create bank transactions")
        return value
    reference: str = Field(min_length=4, max_length=100)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    currency: str = Field(default="ETB", min_length=3, max_length=3)
    sender_name: str | None = Field(default=None, max_length=150)
    sender_phone: str | None = Field(default=None, max_length=20)
    sender_account_hint: str | None = Field(default=None, max_length=50)
    received_at: AwareDatetime  # must include a timezone, e.g. 2026-11-05T14:30:00+03:00
    occurred_at: AwareDatetime | None = None
    raw_message: str = Field(min_length=1, max_length=2000)


class IngestResult(BaseModel):
    transaction_id: uuid.UUID
    status: BankTransactionStatus
    duplicate: bool


class BankTransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    device_id: uuid.UUID
    receiving_account_id: uuid.UUID | None
    method: PaymentMethod
    reference: str
    amount: Decimal
    currency: str
    sender_name: str | None
    sender_phone: str | None
    sender_account_hint: str | None
    received_at: datetime
    occurred_at: datetime | None
    raw_message: str
    source_receipt_id: str | None
    cbe_status: str | None
    cbe_verified: bool | None
    cbe_recipient_matches: bool | None
    cbe_credit_account_hint: str | None
    status: BankTransactionStatus
    payment_id: uuid.UUID | None
    matched_at: datetime | None
    admin_note: str | None
    created_at: datetime


# ----- raw SMS from the Android app -----
class SmsIn(BaseModel):
    sender: str | None = Field(default=None, max_length=50)
    body: str = Field(min_length=1, max_length=2000)
    received_at: AwareDatetime  # when the phone received the SMS, with timezone


class SmsResult(BaseModel):
    message_id: uuid.UUID | None = None
    status: MessageStatus
    duplicate: bool
    transaction_id: uuid.UUID | None = None
    transaction_status: BankTransactionStatus | None = None


class DeviceMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    device_id: uuid.UUID
    sender: str | None
    body: str | None
    received_at: datetime
    status: MessageStatus
    provider: str | None
    detail: str | None
    bank_transaction_id: uuid.UUID | None
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    created_at: datetime


# ----- payments (admin view) -----
class PaymentAdminOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    method: PaymentMethod
    status: PaymentStatus
    amount: Decimal
    currency: str
    receiving_account_id: uuid.UUID | None
    claimed_reference: str | None
    payer_name: str | None
    payer_phone: str | None
    payer_account: str | None
    proof_url: str | None
    verification_method: VerificationMethod | None
    review_reason: str | None
    admin_note: str | None
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    verified_at: datetime | None
    created_at: datetime


class PaymentAdminListOut(PaymentAdminOut):
    order_number: str
    customer: CustomerOut


class ApproveIn(BaseModel):
    bank_transaction_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=500)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)



class AdminIdentityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    email: str
    role: str


class LatestPaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    method: PaymentMethod
    status: PaymentStatus
    amount: Decimal
    currency: str
    created_at: datetime


class OrderItemAdminOut(OrderItemOut):
    buying_cost_snapshot: Decimal | None = None

    @property
    def gross_profit(self) -> Decimal | None:
        if self.buying_cost_snapshot is None:
            return None
        return self.unit_price * self.quantity - self.buying_cost_snapshot


class OrderAdminListOut(OrderOut):
    items: list[OrderItemAdminOut]
    customer: CustomerOut
    latest_payment: LatestPaymentOut | None = None
    assigned_admin: AdminIdentityOut | None = None


class OrderAdminPageOut(BaseModel):
    items: list[OrderAdminListOut]
    total: int
    limit: int
    offset: int


class AppliedRewardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    campaign_id: uuid.UUID
    campaign_name: str
    campaign_type: CampaignType
    reward_type: RewardType
    reward_value: Decimal
    currency: str
    claim_status: RewardClaimStatus
    reserved_cost: Decimal
    actual_cost: Decimal


class OrderAdminDetail(OrderOut):
    items: list[OrderItemAdminOut]
    customer: CustomerOut
    payments: list[PaymentAdminOut]
    latest_payment: LatestPaymentOut | None = None
    assigned_admin: AdminIdentityOut | None = None
    applied_reward: AppliedRewardOut | None = None
