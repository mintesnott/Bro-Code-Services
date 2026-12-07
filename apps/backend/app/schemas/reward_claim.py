import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.rewards import RewardClaimStatus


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


class RewardClaimListAdminOut(RewardClaimAdminOut):
    campaign_name: str
    campaign_type: str
    reward_type: str
    customer_full_name: str
    customer_telegram_id: int | None
    customer_telegram_username: str | None
    customer_phone: str | None
    created_at: datetime
    qualified_at: datetime | None


class PersonalGiftAssignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: uuid.UUID


class RewardDeliveryConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delivery_reference: str | None = Field(default=None, max_length=255)
    delivery_notes: str | None = Field(default=None, max_length=2000)
    delivery_details: dict[str, str] = Field(default_factory=dict)

    @field_validator("delivery_details")
    @classmethod
    def normalize_delivery_details(cls, value):
        normalized = {}
        for key, item in value.items():
            key = key.strip()
            item = item.strip()
            if not key:
                raise ValueError("Delivery detail keys cannot be blank.")
            if key in normalized:
                raise ValueError(f"Duplicate delivery detail field: {key}.")
            if item:
                normalized[key] = item
        return normalized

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
    delivery_details: dict[str, str]
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class RewardProgressClaimOut(BaseModel):
    id: uuid.UUID
    status: RewardClaimStatus
    reserved_cost: Decimal
    actual_cost: Decimal
    claimed_at: datetime


class ReferralProgressAdminOut(BaseModel):
    id: uuid.UUID
    campaign_id: uuid.UUID
    campaign_name: str
    referrals_required: int
    referral_status: str
    created_at: datetime
    qualified_at: datetime | None
    qualifying_order_id: uuid.UUID | None
    referrer_customer_id: uuid.UUID
    referrer_full_name: str
    referrer_telegram_id: int | None
    referrer_telegram_username: str | None
    referrer_phone: str | None
    referred_customer_id: uuid.UUID
    referred_full_name: str
    referred_telegram_id: int | None
    referred_telegram_username: str | None
    referred_phone: str | None
    referrer_qualified_count: int
    reward_claim: RewardProgressClaimOut | None


class MilestoneProgressAdminOut(BaseModel):
    campaign_id: uuid.UUID
    campaign_name: str
    currency: str
    is_active: bool
    minimum_paid_orders: int
    budget_limit: Decimal
    reserved_budget: Decimal
    spent_budget: Decimal
    customer_id: uuid.UUID
    customer_full_name: str
    customer_telegram_id: int | None
    customer_telegram_username: str | None
    customer_phone: str | None
    completed_order_count: int
    qualifying_order_id: uuid.UUID | None
    qualified_at: datetime | None
    reward_claim: RewardProgressClaimOut | None
    allocation_status: str
