import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models import PaymentMethod, VerificationMethod, WalletDepositStatus
from app.schemas.order import CustomerOut, OrderItemIn


class MiniAppAuthIn(BaseModel):
    init_data: str = Field(min_length=1, max_length=16384)


class MiniAppAuthOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    customer: CustomerOut



class MiniAppProfileOut(BaseModel):
    full_name: str
    telegram_username: str | None
    phone: str | None
    bep20_address: str | None
    polygon_address: str | None
    member_since: datetime
    orders_total: int
    orders_completed: int


class MiniAppCryptoAddressesIn(BaseModel):
    bep20_address: str | None = Field(default=None, max_length=42)
    polygon_address: str | None = Field(default=None, max_length=42)


class MiniAppPhoneUpdateIn(BaseModel):
    phone: str = Field(min_length=9, max_length=20)


class MiniAppWalletDepositCreateIn(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    method: Literal["telebirr", "bank_transfer"]
    reference: str | None = Field(default=None, min_length=4, max_length=100)
    receiving_account_id: uuid.UUID | None = None
    cbe_receipt_url: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_payment_details(self):
        if self.method == "telebirr":
            if not self.reference:
                raise ValueError("A Telebirr transaction reference is required")
            if self.cbe_receipt_url:
                raise ValueError("A CBE receipt link is only valid for bank transfers")
        elif not (self.cbe_receipt_url or "").strip():
            raise ValueError("A CBE receipt link is required for bank transfer deposits")
        return self


class MiniAppWalletDepositOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    amount: Decimal
    currency: str
    method: PaymentMethod
    status: WalletDepositStatus
    receiving_account_id: uuid.UUID | None
    claimed_reference: str | None
    verification_method: VerificationMethod | None
    review_reason: str | None
    created_at: datetime
    verified_at: datetime | None


class MiniAppPaymentClaimIn(BaseModel):
    method: PaymentMethod
    reference: str | None = Field(default=None, min_length=4, max_length=500)
    receiving_account_id: uuid.UUID | None = None
    pasted_text: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_payment_details(self):
        if self.method == PaymentMethod.WALLET:
            raise ValueError("Use wallet payment instead")
        if not self.reference and not (self.pasted_text or "").strip():
            raise ValueError("A transaction reference or CBE receipt link is required")
        return self


class MiniAppOrderCreateIn(BaseModel):
    items: list[OrderItemIn] = Field(min_length=1, max_length=20)
    notes: str | None = Field(default=None, max_length=500)
    reward_code: str | None = Field(default=None, min_length=1, max_length=128)


class MiniAppCartCheckoutIn(BaseModel):
    reward_code: str | None = Field(default=None, min_length=1, max_length=128)


class MiniAppCartRewardPreviewIn(BaseModel):
    reward_code: str = Field(min_length=1, max_length=128)


class MiniAppOrderRewardPreviewIn(BaseModel):
    items: list[OrderItemIn] = Field(min_length=1, max_length=20)
    reward_code: str = Field(min_length=1, max_length=128)


class MiniAppReferralInviteIn(BaseModel):
    campaign_id: uuid.UUID
