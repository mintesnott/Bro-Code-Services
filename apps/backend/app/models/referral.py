import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin

reward_campaign_products = Table(
    "reward_campaign_products",
    Base.metadata,
    Column("campaign_id", Uuid, ForeignKey("reward_campaigns.id", ondelete="CASCADE"), primary_key=True),
    Column("product_id", Uuid, ForeignKey("products.id", ondelete="RESTRICT"), primary_key=True),
)


reward_campaign_services = Table(
    "reward_campaign_services",
    Base.metadata,
    Column(
        "campaign_id",
        Uuid,
        ForeignKey("reward_campaigns.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "service_id",
        Uuid,
        ForeignKey("services.id", ondelete="RESTRICT"),
        primary_key=True,
    ),
)


class ServiceTransaction(UUIDPKMixin, TimestampMixin, Base):
    """Admin-recorded evidence that a customer completed a service."""

    __tablename__ = "service_transactions"

    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="RESTRICT"), index=True
    )
    service_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("services.id", ondelete="RESTRICT"), index=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("admin_users.id", ondelete="SET NULL")
    )
    amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )
    currency: Mapped[str] = mapped_column(String(3), default="ETB")
    reference: Mapped[str | None] = mapped_column(String(120), unique=True)
    note: Mapped[str | None] = mapped_column(Text)


class ReferralInvite(UUIDPKMixin, TimestampMixin, Base):
    """Hashed, revocable Telegram referral start parameter."""

    __tablename__ = "referral_invites"

    __table_args__ = (
        UniqueConstraint("code_hash", name="referral_invites_code_hash_key"),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("reward_campaigns.id", ondelete="RESTRICT"), index=True
    )
    referrer_customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="RESTRICT"), index=True
    )
    code_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
