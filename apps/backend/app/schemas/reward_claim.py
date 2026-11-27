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


class RewardDeliveryConfirmIn(BaseModel):
    delivery_reference: str | None = Field(default=None, max_length=255)
    delivery_notes: str | None = Field(default=None, max_length=2000)

    @field_validator("delivery_reference", "delivery_notes", mode="before")
    @classmethod
    def normalize_optional_text(cls, value):
        if isinstance(value, str):
            return value.strip() or None
        return value

    @field_validator("delivery_notes")
    @classmethod
    def require_delivery_evidence(cls, value, info):
        if not value and not info.data.get("delivery_reference"):
            raise ValueError(
                "Provide a delivery reference or delivery notes."
            )
        return value


class RewardDeliveryAdminOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    claim_id: uuid.UUID
    product_id: uuid.UUID
    product_name_snapshot: str
    product_details_snapshot: dict
    product_input_fields_snapshot: list
    quantity: int
    customer_snapshot: dict
    status: str
    delivery_reference: str | None
    delivery_notes: str | None
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
