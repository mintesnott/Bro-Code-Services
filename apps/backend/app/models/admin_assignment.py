from datetime import datetime
import uuid

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class OrderAssignment(UUIDPKMixin, TimestampMixin, Base):
    """Permanent assignment of one paid order to one Telegram admin."""

    __tablename__ = "order_assignments"

    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("orders.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )
    assigned_admin_telegram_id: Mapped[int] = mapped_column(
        BigInteger, nullable=False, index=True
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    fulfilled_by_telegram_id: Mapped[int | None] = mapped_column(BigInteger)
    fulfilled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AdminNotificationOutbox(UUIDPKMixin, TimestampMixin, Base):
    """Durable notification work; retries always target the original admin."""

    __tablename__ = "admin_notification_outbox"
    __table_args__ = (
        Index("ix_admin_outbox_due", "status", "next_attempt_at"),
    )

    assignment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("order_assignments.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    assigned_admin_telegram_id: Mapped[int] = mapped_column(
        BigInteger, nullable=False, index=True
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


class AdminRotation(Base):
    """Singleton row serializing round-robin assignment across transactions."""

    __tablename__ = "admin_rotation"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    last_admin_telegram_id: Mapped[int | None] = mapped_column(BigInteger)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
