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


class RewardCustomerNotificationOutbox(UUIDPKMixin, TimestampMixin, Base):
    """Durable customer Telegram notifications for reward lifecycle events."""

    __tablename__ = "reward_customer_notification_outbox"
    __table_args__ = (
        UniqueConstraint(
            "claim_id",
            "event_type",
            name="uq_reward_customer_notification_claim_event",
        ),
        Index(
            "ix_reward_customer_notification_due",
            "status",
            "next_attempt_at",
        ),
    )

    claim_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("reward_claims.id", ondelete="RESTRICT"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    recipient_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_token: Mapped[Uuid | None] = mapped_column(Uuid)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
