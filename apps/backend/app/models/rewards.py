import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin
from app.models.referral import (
    reward_campaign_products,
    reward_campaign_services,
)


class CampaignType(str, enum.Enum):
    DISCOUNT = "discount"
    PERSONAL_GIFT = "personal_gift"
    REFERRAL = "referral"
    MILESTONE = "milestone"
    LUCKY_DRAW = "lucky_draw"


class RewardType(str, enum.Enum):
    PERCENTAGE = "percentage"
    FIXED_AMOUNT = "fixed_amount"
    STORE_CREDIT = "store_credit"
    FREE_ADDON = "free_addon"
    PHYSICAL_GIFT = "physical_gift"
    DRAW_ENTRY = "draw_entry"


class RewardClaimStatus(str, enum.Enum):
    RESERVED = "reserved"
    LATE_RESERVED = "late_reserved"
    LATE_REDEEMED = "late_redeemed"
    APPROVED = "approved"
    AWARDED = "awarded"
    REDEEMED = "redeemed"
    FULFILLED = "fulfilled"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class ReferralStatus(str, enum.Enum):
    PENDING = "pending"
    QUALIFIED = "qualified"
    REWARDED = "rewarded"
    REJECTED = "rejected"


class RewardTransactionType(str, enum.Enum):
    RESERVE = "reserve"
    RELEASE = "release"
    SPEND = "spend"
    ADJUSTMENT = "adjustment"


class RewardCampaign(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "reward_campaigns"
    __table_args__ = (
        CheckConstraint(
            "budget_limit >= 0",
            name="ck_reward_campaign_budget_limit_nonnegative",
        ),
        CheckConstraint(
            "reserved_budget >= 0",
            name="ck_reward_campaign_reserved_budget_nonnegative",
        ),
        CheckConstraint(
            "spent_budget >= 0",
            name="ck_reward_campaign_spent_budget_nonnegative",
        ),
        CheckConstraint(
            "budget_limit >= reserved_budget + spent_budget",
            name="ck_reward_campaign_budget_not_exceeded",
        ),
        CheckConstraint(
            "reward_value >= 0",
            name="ck_reward_campaign_reward_value_nonnegative",
        ),
        CheckConstraint(
            "reward_cost >= 0",
            name="ck_reward_campaign_reward_cost_nonnegative",
        ),
        CheckConstraint(
            "reward_quantity >= 1",
            name="ck_reward_campaign_reward_quantity_positive",
        ),
        CheckConstraint(
            "max_discount_amount IS NULL OR max_discount_amount >= 0",
            name="ck_reward_campaign_max_discount_nonnegative",
        ),
        CheckConstraint(
            "minimum_purchase_amount IS NULL OR minimum_purchase_amount >= 0",
            name="ck_reward_campaign_min_purchase_nonnegative",
        ),
        CheckConstraint(
            "ends_at IS NULL OR ends_at > starts_at",
            name="ck_reward_campaign_end_after_start",
        ),
        CheckConstraint(
            "max_claims IS NULL OR max_claims >= 1",
            name="ck_reward_campaign_max_claims_positive",
        ),
        CheckConstraint(
            "max_winners IS NULL OR max_winners >= 1",
            name="ck_reward_campaign_max_winners_positive",
        ),
        CheckConstraint(
            """
            campaign_type <> 'LUCKY_DRAW'
            OR max_claims IS NULL
            OR max_winners IS NULL
            OR max_winners <= max_claims
            """,
            name="ck_reward_campaign_winners_within_claims",
        ),
        CheckConstraint(
            "campaign_type <> 'REFERRAL' OR max_winners IS NOT NULL",
            name="ck_reward_campaign_referral_winner_limit",
        ),
        CheckConstraint(
            "campaign_type <> 'REFERRAL' OR ends_at IS NOT NULL",
            name="ck_reward_campaign_referral_end_required",
        ),
        CheckConstraint(
            "campaign_type <> 'LUCKY_DRAW' OR max_winners IS NOT NULL",
            name="ck_reward_campaign_lucky_draw_winner_limit",
        ),
        CheckConstraint(
            "campaign_type <> 'MILESTONE' OR max_winners IS NOT NULL",
            name="ck_reward_campaign_milestone_winner_limit",
        ),
        CheckConstraint(
            "minimum_paid_orders >= 0",
            name="ck_reward_campaign_minimum_paid_orders_nonnegative",
        ),
        CheckConstraint(
            "referrals_required >= 1",
            name="ck_reward_campaign_referrals_required_positive",
        ),
        Index("ix_reward_campaigns_type_active", "campaign_type", "is_active"),
        Index("ix_reward_campaigns_dates", "starts_at", "ends_at"),
    )

    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(Text)

    campaign_type: Mapped[CampaignType] = mapped_column(
        Enum(CampaignType, native_enum=False, length=30),
        index=True,
    )
    reward_type: Mapped[RewardType] = mapped_column(
        Enum(RewardType, native_enum=False, length=30)
    )

    reward_value: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    reward_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )
    currency: Mapped[str] = mapped_column(String(3), default="ETB")
    reward_product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("products.id", ondelete="RESTRICT"), nullable=True
    )
    reward_quantity: Mapped[int] = mapped_column(
        Integer, default=1, server_default="1", nullable=False
    )

    max_discount_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    minimum_purchase_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    minimum_paid_orders: Mapped[int] = mapped_column(Integer, default=0)
    referrals_required: Mapped[int] = mapped_column(Integer, default=3)
    minimum_service_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    eligible_services = relationship(
        "Service", secondary=reward_campaign_services, lazy="selectin"
    )
    @property
    def eligible_service_ids(self) -> list[uuid.UUID]:
        return [service.id for service in self.eligible_services]

    minimum_qualifying_order_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2)
    )
    eligible_products = relationship(
        "Product", secondary=reward_campaign_products, lazy="selectin"
    )

    @property
    def eligible_product_ids(self) -> list[uuid.UUID]:
        return [product.id for product in self.eligible_products]

    max_claims: Mapped[int | None] = mapped_column(Integer)
    max_winners: Mapped[int | None] = mapped_column(Integer)
    budget_limit: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    reserved_budget: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )
    spent_budget: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )

    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(default=False)

    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("admin_users.id", ondelete="SET NULL")
    )


class RewardClaim(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "reward_claims"
    __table_args__ = (
        Index(
            "uq_reward_claim_campaign_customer_active",
            "campaign_id",
            "customer_id",
            unique=True,
            postgresql_where=text(
                "status IN ('RESERVED', 'LATE_RESERVED', 'APPROVED', 'AWARDED', 'REDEEMED', 'LATE_REDEEMED', 'FULFILLED')"
            ),
        ),
        CheckConstraint(
            "reserved_cost >= 0",
            name="ck_reward_claim_reserved_cost_nonnegative",
        ),
        CheckConstraint(
            "actual_cost >= 0",
            name="ck_reward_claim_actual_cost_nonnegative",
        ),
        Index("ix_reward_claims_customer_status", "customer_id", "status"),
        Index("ix_reward_claims_campaign_status", "campaign_id", "status"),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("reward_campaigns.id", ondelete="RESTRICT"), index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="RESTRICT"), index=True
    )

    code_hash: Mapped[str | None] = mapped_column(
        String(64), unique=True, index=True
    )

    status: Mapped[RewardClaimStatus] = mapped_column(
        Enum(RewardClaimStatus, native_enum=False, length=20),
        default=RewardClaimStatus.RESERVED,
        index=True,
    )

    reserved_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )
    actual_cost: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )

    order_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("orders.id", ondelete="SET NULL"), unique=True
    )

    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    redeemed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("admin_users.id", ondelete="SET NULL")
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    fulfilled_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("admin_users.id", ondelete="SET NULL")
    )
    fulfilled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    rejected_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("admin_users.id", ondelete="SET NULL")
    )
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(Text)


class RewardDelivery(UUIDPKMixin, TimestampMixin, Base):
    """Manual fulfillment record for a digital campaign reward."""

    __tablename__ = "reward_deliveries"
    __table_args__ = (
        CheckConstraint("quantity >= 1", name="ck_reward_delivery_quantity_positive"),
        CheckConstraint(
            "status IN ('pending', 'delivered', 'cancelled')",
            name="ck_reward_delivery_status_valid",
        ),
        Index("ix_reward_deliveries_status_created", "status", "created_at"),
    )

    claim_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("reward_claims.id", ondelete="RESTRICT"),
        unique=True, nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    product_name_snapshot: Mapped[str] = mapped_column(String(150), nullable=False)
    product_details_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    product_input_fields_snapshot: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    customer_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    delivery_reference: Mapped[str | None] = mapped_column(String(255))
    delivery_notes: Mapped[str | None] = mapped_column(Text)
    delivery_details: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("admin_users.id", ondelete="SET NULL")
    )


class RewardDeliveryOutbox(UUIDPKMixin, TimestampMixin, Base):
    """Durable admin notification work for manual reward delivery."""

    __tablename__ = "reward_delivery_outbox"
    __table_args__ = (
        Index("ix_reward_delivery_outbox_due", "status", "next_attempt_at"),
    )

    claim_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("reward_claims.id", ondelete="CASCADE"),
        unique=True, nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_token: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)


class RewardCampaignEventOutbox(UUIDPKMixin, TimestampMixin, Base):
    """Durable notifications for campaign-level events."""

    __tablename__ = "reward_campaign_event_outbox"
    __table_args__ = (
        UniqueConstraint(
            "campaign_id",
            "event_type",
            name="uq_reward_campaign_event_outbox_campaign_event",
        ),
        Index(
            "ix_reward_campaign_event_outbox_due",
            "status",
            "next_attempt_at",
        ),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("reward_campaigns.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_token: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)



class RewardCampaignDraw(UUIDPKMixin, TimestampMixin, Base):
    """Immutable audit record for the single draw executed for a campaign."""

    __tablename__ = "reward_campaign_draws"
    __table_args__ = (
        UniqueConstraint("campaign_id", name="uq_reward_campaign_draw_campaign"),
        CheckConstraint(
            "eligible_entries_count >= 0",
            name="ck_reward_campaign_draw_entries_nonnegative",
        ),
        CheckConstraint(
            "winner_count >= 0 AND winner_count <= eligible_entries_count",
            name="ck_reward_campaign_draw_winner_count_valid",
        ),
        CheckConstraint(
            "selection_method <> ''",
            name="ck_reward_campaign_draw_selection_method_nonempty",
        ),
        Index("ix_reward_campaign_draws_executed_at", "executed_at"),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("reward_campaigns.id", ondelete="RESTRICT"),
        nullable=False,
    )
    executed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("admin_users.id", ondelete="SET NULL")
    )
    executed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    eligible_entries_count: Mapped[int] = mapped_column(Integer, nullable=False)
    winner_count: Mapped[int] = mapped_column(Integer, nullable=False)
    selection_method: Mapped[str] = mapped_column(
        String(40), nullable=False, server_default="secure_random_v1"
    )


class RewardCampaignDrawWinner(UUIDPKMixin, TimestampMixin, Base):
    """A permanently recorded winner in a campaign draw."""

    __tablename__ = "reward_campaign_draw_winners"
    __table_args__ = (
        UniqueConstraint(
            "draw_id", "claim_id",
            name="uq_reward_campaign_draw_winner_claim",
        ),
        UniqueConstraint(
            "draw_id", "position",
            name="uq_reward_campaign_draw_winner_position",
        ),
        CheckConstraint("position >= 1", name="ck_reward_campaign_draw_winner_position_positive"),
        Index("ix_reward_campaign_draw_winners_claim_id", "claim_id"),
    )

    draw_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("reward_campaign_draws.id", ondelete="RESTRICT"),
        nullable=False,
    )
    claim_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("reward_claims.id", ondelete="RESTRICT"),
        nullable=False,
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class Referral(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "referrals"
    __table_args__ = (
        UniqueConstraint(
            "campaign_id",
            "referred_customer_id",
            name="uq_referral_campaign_referred_customer",
        ),
        UniqueConstraint(
            "campaign_id",
            "qualifying_service_transaction_id",
            name="uq_referral_campaign_qualifying_service_transaction",
        ),
        CheckConstraint(
            "referrer_customer_id <> referred_customer_id",
            name="ck_referral_not_self_referred",
        ),
        Index("ix_referrals_referrer_status", "referrer_customer_id", "status"),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("reward_campaigns.id", ondelete="RESTRICT"), index=True
    )
    referrer_customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="RESTRICT"), index=True
    )
    referred_customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="RESTRICT"), index=True
    )

    # Product orders qualify referrals. The service transaction field remains
    # for historical database compatibility only.
    qualifying_order_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("orders.id", ondelete="SET NULL"), unique=True
    )
    qualifying_service_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("service_transactions.id", ondelete="SET NULL"),
    )

    status: Mapped[ReferralStatus] = mapped_column(
        Enum(ReferralStatus, native_enum=False, length=20),
        default=ReferralStatus.PENDING,
        index=True,
    )
    qualified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RewardTransaction(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "reward_transactions"
    __table_args__ = (
        CheckConstraint(
            "amount >= 0",
            name="ck_reward_transaction_amount_nonnegative",
        ),
        Index("ix_reward_transactions_campaign_created", "campaign_id", "created_at"),
        Index("ix_reward_transactions_customer_created", "customer_id", "created_at"),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("reward_campaigns.id", ondelete="RESTRICT"), index=True
    )
    claim_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("reward_claims.id", ondelete="SET NULL"), index=True
    )
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="SET NULL"), index=True
    )
    order_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("orders.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("admin_users.id", ondelete="SET NULL")
    )

    transaction_type: Mapped[RewardTransactionType] = mapped_column(
        Enum(RewardTransactionType, native_enum=False, length=20)
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3), default="ETB")
    idempotency_key: Mapped[str | None] = mapped_column(
        String(100), unique=True
    )
    note: Mapped[str | None] = mapped_column(Text)
