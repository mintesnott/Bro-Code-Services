import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ServiceTransactionCreate(BaseModel):
    customer_id: uuid.UUID
    service_id: uuid.UUID
    amount: Decimal = Field(default=Decimal("0.00"), ge=0, max_digits=12, decimal_places=2)
    currency: str = Field(default="ETB", min_length=3, max_length=3)
    reference: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        value = value.strip().upper()
        if len(value) != 3 or not value.isalpha():
            raise ValueError("Currency must be a three-letter code")
        return value

    @field_validator("reference", "note")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class ServiceTransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    customer_id: uuid.UUID
    service_id: uuid.UUID
    created_by: uuid.UUID | None
    amount: Decimal
    currency: str
    reference: str | None
    note: str | None
    created_at: datetime
    updated_at: datetime

class ServiceTransactionRecordOut(BaseModel):
    transaction: ServiceTransactionOut
    referrals_qualified: int
    rewards_issued: int
