import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class BotReferralInviteCreate(BaseModel):
    telegram_id: int = Field(gt=0)
    campaign_id: uuid.UUID


class BotReferralInviteOut(BaseModel):
    campaign_id: uuid.UUID
    start_parameter: str
    expires_at: datetime | None
    name: str
    description: str | None
    eligible_product_names: list[str] = Field(default_factory=list)
    reward_type: str
    reward_value: Decimal
    currency: str
    referrals_required: int
    minimum_qualifying_order_amount: Decimal | None
    max_winners: int | None


class ReferralCodeIn(BaseModel):
    referral_code: str | None = Field(default=None, max_length=64)

class BotReferralCampaignOut(BaseModel):
    campaign_id: uuid.UUID
    name: str
    description: str | None
    reward_type: str
    reward_value: Decimal
    reward_cost: Decimal
    currency: str
    referrals_required: int
    minimum_qualifying_order_amount: Decimal | None
    eligible_product_names: list[str] = Field(default_factory=list)
    max_winners: int | None
    starts_at: datetime
    ends_at: datetime | None


class BotReferralProgressOut(BotReferralCampaignOut):
    pending_referrals: int
    qualified_referrals: int
    claim_status: str | None
