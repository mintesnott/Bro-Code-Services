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
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class WalletTransactionNotificationOutbox(UUIDPKMixin, TimestampMixin, Base):
    """Durable Telegram delivery for a customer wallet transaction."""

    __tablename__ = "wallet_transaction_notification_outbox"
    __table_args__ = (
        UniqueConstraint(
            "wallet_transaction_id",
            "event_type",
            "recipient_telegram_id",
            name="uq_wallet_transaction_notification_event_recipient",
        ),
        Index(
            "ix_wallet_transaction_notification_due",
            "status",
            "next_attempt_at",
        ),
    )

    wallet_transaction_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("wallet_transactions.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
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
    lease_token: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
