import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class CampaignNotificationEvent(UUIDPKMixin, TimestampMixin, Base):
    """One durable customer announcement for each campaign activation."""

    __tablename__ = "campaign_notification_events"
    __table_args__ = (
        Index(
            "ix_campaign_notification_events_campaign_created",
            "campaign_id",
            "created_at",
        ),
    )

    campaign_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("reward_campaigns.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    campaign_snapshot: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    scheduled_for: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class CampaignNotificationOutbox(UUIDPKMixin, TimestampMixin, Base):
    """Per-customer delivery state for campaign announcements."""

    __tablename__ = "campaign_notification_outbox"
    __table_args__ = (
        UniqueConstraint(
            "event_id",
            "customer_id",
            name="uq_campaign_notification_event_customer",
        ),
        Index(
            "ix_campaign_notification_outbox_due",
            "status",
            "next_attempt_at",
        ),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("campaign_notification_events.id", ondelete="CASCADE"),
        nullable=False,
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
    )
    recipient_telegram_id: Mapped[int] = mapped_column(
        BigInteger, nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    locked_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    lease_token: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
