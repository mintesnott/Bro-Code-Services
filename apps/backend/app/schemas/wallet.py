import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models import (
    PaymentMethod,
    VerificationMethod,
    WalletDepositStatus,
    WalletTransactionType,
)


class WalletDepositCreateIn(BaseModel):
    telegram_id: int
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    method: Literal["telebirr", "bank_transfer"]
    reference: str | None = Field(default=None, min_length=4, max_length=100)
    receiving_account_id: uuid.UUID | None = None
    payer_name: str | None = Field(default=None, max_length=150)
    payer_phone: str | None = Field(default=None, max_length=20)
    payer_account: str | None = Field(default=None, max_length=50)
    proof_url: str | None = Field(default=None, max_length=500)


class WalletOut(BaseModel):
    balance: Decimal
    currency: str


class WalletDepositOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    amount: Decimal
    currency: str
    method: PaymentMethod
    status: WalletDepositStatus
    receiving_account_id: uuid.UUID | None
    claimed_reference: str | None
    payer_name: str | None
    payer_phone: str | None
    proof_url: str | None
    verification_method: VerificationMethod | None
    review_reason: str | None
    created_at: datetime
    verified_at: datetime | None


class WalletTransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    transaction_type: WalletTransactionType
    amount: Decimal
    currency: str
    balance_after: Decimal
    note: str | None
    created_at: datetime



class WalletDepositAdminOut(WalletDepositOut):
    customer_id: uuid.UUID
    customer_full_name: str
    customer_telegram_id: int | None
    customer_telegram_username: str | None
    customer_phone: str | None
    receiving_account_label: str | None
    admin_note: str | None
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None


class WalletDepositApproveIn(BaseModel):
    bank_transaction_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=500)


class WalletDepositRejectIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)

class WalletReceivingAccountSummary(BaseModel):
    receiving_account_id: uuid.UUID | None
    receiving_account_label: str
    verified_amount: Decimal
    transaction_count: int


class WalletSummaryOut(BaseModel):
    total_customer_liability: Decimal
    customers_with_positive_balance: int
    total_verified_incoming_funds: Decimal
    total_wallet_customers: int
    receiving_accounts: list[WalletReceivingAccountSummary]


class WalletCustomerBalanceOut(BaseModel):
    wallet_account_id: uuid.UUID
    customer_id: uuid.UUID
    customer_full_name: str
    customer_telegram_id: int | None
    customer_telegram_username: str | None
    customer_phone: str | None
    balance: Decimal
    currency: str


class WalletCustomerBalancePageOut(BaseModel):
    items: list[WalletCustomerBalanceOut]
    total: int
    limit: int
    offset: int
