import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.rewards import RewardClaimStatus


class RewardClaimRejectIn(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason", mode="before")
    @classmethod
    def normalize_reason(cls, value):
        if isinstance(value, str):
            return value.strip()
        return value


class RewardClaimAdminOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    campaign_id: uuid.UUID
    customer_id: uuid.UUID
    status: RewardClaimStatus
    reserved_cost: Decimal
    actual_cost: Decimal
    claimed_at: datetime
    expires_at: datetime | None
    approved_by: uuid.UUID | None
    approved_at: datetime | None
    fulfilled_by: uuid.UUID | None
    fulfilled_at: datetime | None
    rejected_by: uuid.UUID | None
    rejected_at: datetime | None
    rejection_reason: str | None
