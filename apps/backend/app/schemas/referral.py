import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class BotReferralInviteCreate(BaseModel):
    telegram_id: int = Field(gt=0)
    campaign_id: uuid.UUID


class BotReferralInviteOut(BaseModel):
    campaign_id: uuid.UUID
    start_parameter: str
    expires_at: datetime | None


class ReferralCodeIn(BaseModel):
    referral_code: str | None = Field(default=None, max_length=64)
