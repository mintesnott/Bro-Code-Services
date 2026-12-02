import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.rewards import CampaignType, RewardType


class RewardCampaignCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    description: str | None = None
    campaign_type: CampaignType
    reward_type: RewardType
    reward_value: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    reward_cost: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    currency: str = Field(default="ETB", min_length=3, max_length=3)
    reward_product_id: uuid.UUID | None = None
    reward_quantity: int = Field(default=1, ge=1)
    max_discount_amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    minimum_purchase_amount: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    minimum_paid_orders: int = Field(default=0, ge=0)
    referrals_required: int = Field(default=3, ge=1)
    minimum_qualifying_order_amount: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    eligible_product_ids: list[uuid.UUID] = Field(default_factory=list)
    max_claims: int | None = Field(default=None, ge=1)
    max_winners: int | None = Field(default=None, ge=1)
    budget_limit: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    starts_at: datetime
    ends_at: datetime | None = None

    @model_validator(mode="after")
    def validate_campaign_configuration(self):
        product_delivery_types = (
            RewardType.FREE_ADDON,
            RewardType.PHYSICAL_GIFT,
        )
        lucky_draw_product = (
            self.campaign_type == CampaignType.LUCKY_DRAW
            and self.reward_type == RewardType.DRAW_ENTRY
        )
        if (
            self.reward_type in product_delivery_types or lucky_draw_product
        ) and self.reward_product_id is None:
            raise ValueError("This reward requires reward_product_id")
        if self.reward_product_id is not None and not (
            self.reward_type in product_delivery_types or lucky_draw_product
        ):
            raise ValueError(
                "reward_product_id is only valid for product rewards or lucky draws"
            )
        if self.reward_type == RewardType.DRAW_ENTRY and not lucky_draw_product:
            raise ValueError("draw_entry rewards are only valid for lucky draws")

        if self.starts_at.tzinfo is None or self.starts_at.utcoffset() is None:
            raise ValueError("starts_at must include a timezone")

        if self.ends_at is not None:
            if self.ends_at.tzinfo is None or self.ends_at.utcoffset() is None:
                raise ValueError("ends_at must include a timezone")
            if self.ends_at <= self.starts_at:
                raise ValueError("ends_at must be later than starts_at")

        if self.reward_cost > self.budget_limit:
            raise ValueError("reward_cost cannot exceed the campaign budget")
        if (
            self.campaign_type not in (CampaignType.REFERRAL, CampaignType.DISCOUNT)
            and self.eligible_product_ids
        ):
            raise ValueError(
                "Eligible products are only supported for discount and referral campaigns"
            )

        if (
            self.campaign_type != CampaignType.REFERRAL
            and self.minimum_qualifying_order_amount is not None
        ):
            raise ValueError(
                "Minimum qualifying order amount is only for referral campaigns"
            )

        if self.campaign_type == CampaignType.DISCOUNT:
            if self.reward_type not in (RewardType.PERCENTAGE, RewardType.FIXED_AMOUNT):
                raise ValueError("Discount campaigns require percentage or fixed_amount rewards")
            if self.reward_type == RewardType.PERCENTAGE:
                if not Decimal(0) < self.reward_value <= Decimal(100):
                    raise ValueError("Percentage must be greater than 0 and at most 100")
                if self.max_discount_amount is None:
                    raise ValueError("Percentage discounts require max_discount_amount")
                if self.reward_cost < self.max_discount_amount:
                    raise ValueError("reward_cost must cover the maximum discount")
            else:
                if self.reward_value <= 0:
                    raise ValueError("Fixed discounts must be greater than zero")
                if self.reward_cost < self.reward_value:
                    raise ValueError("reward_cost must cover the fixed discount")

        elif self.campaign_type == CampaignType.LUCKY_DRAW:
            if self.reward_type != RewardType.DRAW_ENTRY:
                raise ValueError("Lucky draws must use draw_entry")
            if self.max_winners != 1:
                raise ValueError("Lucky draws must have exactly one winner")
            if self.ends_at is None:
                raise ValueError("Lucky draws require ends_at")
            if self.reward_quantity != 1:
                raise ValueError("Lucky-draw prizes must have quantity 1")
            if self.max_claims is not None and self.max_winners > self.max_claims:
                raise ValueError("max_winners cannot exceed max_claims")

            required_prize_budget = self.reward_cost
            if required_prize_budget > self.budget_limit:
                raise ValueError("Campaign budget cannot cover the lucky-draw prize")

        elif self.campaign_type == CampaignType.PERSONAL_GIFT:
            if self.reward_type not in (
                RewardType.STORE_CREDIT, RewardType.FREE_ADDON, RewardType.PHYSICAL_GIFT
            ):
                raise ValueError("Personal gifts require a gift, add-on, or store-credit reward")
            if self.reward_type == RewardType.STORE_CREDIT and self.reward_cost < self.reward_value:
                raise ValueError("reward_cost must cover the store-credit value")

        elif self.campaign_type == CampaignType.REFERRAL:
            allowed_referral_rewards = (
                RewardType.STORE_CREDIT,
                RewardType.FREE_ADDON,
                RewardType.PHYSICAL_GIFT,
            )
            if self.reward_type not in allowed_referral_rewards:
                raise ValueError(
                    "Referral campaigns require store_credit, free_addon, or physical_gift rewards"
                )
            if self.reward_value <= 0:
                raise ValueError("Referral reward value must be greater than zero")
            if self.max_winners is None:
                raise ValueError("Referral campaigns require max_winners")
            if self.ends_at is None:
                raise ValueError("Referral campaigns require ends_at")
            required_reward_budget = self.max_winners * self.reward_cost
            if required_reward_budget > self.budget_limit:
                raise ValueError(
                    "Campaign budget cannot cover all potential referral rewards"
                )
            if (
                self.reward_type == RewardType.STORE_CREDIT
                and self.reward_cost < self.reward_value
            ):
                raise ValueError("reward_cost must cover the store-credit value")

        elif self.campaign_type == CampaignType.MILESTONE:
            if self.reward_type == RewardType.DRAW_ENTRY:
                raise ValueError("Milestone rewards cannot be draw entries")
            if self.minimum_paid_orders < 1:
                raise ValueError("Milestone campaigns require at least one paid order")
            if self.max_winners is None:
                raise ValueError("Milestone campaigns require max_winners")

        return self


class RewardCampaignUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reward_product_id: uuid.UUID | None = None
    reward_quantity: int | None = Field(default=None, ge=1)

    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = None
    reward_type: RewardType | None = None
    reward_value: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    reward_cost: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    max_discount_amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    minimum_purchase_amount: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    minimum_paid_orders: int | None = Field(default=None, ge=0)
    referrals_required: int | None = Field(default=None, ge=1)
    minimum_qualifying_order_amount: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    eligible_product_ids: list[uuid.UUID] | None = None
    max_claims: int | None = Field(default=None, ge=1)
    max_winners: int | None = Field(default=None, ge=1)
    budget_limit: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    starts_at: datetime | None = None
    ends_at: datetime | None = None


class RewardCampaignOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    reward_product_id: uuid.UUID | None
    reward_quantity: int

    id: uuid.UUID
    name: str
    description: str | None
    campaign_type: CampaignType
    reward_type: RewardType
    reward_value: Decimal
    reward_cost: Decimal
    currency: str
    max_discount_amount: Decimal | None
    minimum_purchase_amount: Decimal | None
    minimum_paid_orders: int
    referrals_required: int
    minimum_qualifying_order_amount: Decimal | None
    eligible_product_ids: list[uuid.UUID]
    max_claims: int | None
    max_winners: int | None
    budget_limit: Decimal
    reserved_budget: Decimal
    spent_budget: Decimal
    starts_at: datetime
    ends_at: datetime | None
    is_active: bool
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class BotCampaignOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    reward_type: RewardType
    reward_value: Decimal
    currency: str
    max_discount_amount: Decimal | None
    minimum_purchase_amount: Decimal | None
    minimum_paid_orders: int
    starts_at: datetime
    ends_at: datetime | None
    remaining_claims: int | None


class BotMyRewardOut(BaseModel):
    claim_id: uuid.UUID
    campaign_name: str
    campaign_type: CampaignType
    reward_type: RewardType
    reward_value: Decimal
    currency: str
    claim_status: str
    claimed_at: datetime
    delivery_status: str | None = None
    delivery_product_name: str | None = None
    delivery_quantity: int | None = None
    delivery_reference: str | None = None
    delivery_notes: str | None = None
    delivery_details: dict = Field(default_factory=dict)


class BotMilestoneProgressOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    reward_type: RewardType
    reward_value: Decimal
    currency: str
    minimum_completed_orders: int
    completed_orders: int
    starts_at: datetime
    ends_at: datetime | None
    claim_status: str | None


class BotLuckyDrawOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    prize_product_name: str
    currency: str
    starts_at: datetime
    ends_at: datetime
    remaining_entries: int | None


class BotLuckyDrawEntryOut(BaseModel):
    entry_id: uuid.UUID
    campaign_id: uuid.UUID
    status: str
    entered_at: datetime
    draw_at: datetime


class RewardCampaignDrawOut(BaseModel):
    draw_id: uuid.UUID
    campaign_id: uuid.UUID
    eligible_entries_count: int
    winner_count: int
    selection_method: str
    executed_at: datetime
    winner_claim_id: uuid.UUID | None


class BotCampaignClaimIn(BaseModel):
    telegram_id: int = Field(gt=0)


class BotCampaignClaimOut(BaseModel):
    claim_id: uuid.UUID
    campaign_id: uuid.UUID
    code: str
    status: str
    claimed_at: datetime
    expires_at: datetime | None
