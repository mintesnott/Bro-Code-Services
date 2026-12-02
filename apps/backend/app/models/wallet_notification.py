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
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class WalletDepositNotificationOutbox(UUIDPKMixin, TimestampMixin, Base):
    """Durable Telegram delivery for one wallet deposit recipient."""

    __tablename__ = "wallet_deposit_notification_outbox"
    __table_args__ = (
        UniqueConstraint(
            "deposit_id",
            "recipient_type",
            "recipient_telegram_id",
            name="uq_wallet_deposit_notification_recipient",
        ),
        Index(
            "ix_wallet_deposit_notification_due",
            "status",
            "next_attempt_at",
        ),
    )

    deposit_id: Mapped[Uuid] = mapped_column(
        Uuid,
        ForeignKey("wallet_deposits.id", ondelete="CASCADE"),
        nullable=False,
    )
    recipient_type: Mapped[str] = mapped_column(
        String(20), nullable=False
    )
    event_type: Mapped[str] = mapped_column(
        String(40), nullable=False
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
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_token: Mapped[Uuid | None] = mapped_column(Uuid, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
