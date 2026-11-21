import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class MessageStatus(str, enum.Enum):
    PAYMENT = "payment"            # recognised incoming credit -> became a bank transaction
    NOT_PAYMENT = "not_payment"    # retained for historical records; new non-payments are not stored
    UNRECOGNIZED = "unrecognized"  # sender/format unknown
    FAILED = "failed"              # looked like a credit but could not be read safely: needs a human
    OUTGOING_REVIEW = "outgoing_review"


class DeviceMessage(UUIDPKMixin, TimestampMixin, Base):
    """Audit log of payment-related, failed, and unrecognized SMS messages.

    Privacy: the body is stored only when an admin may need it (payments and failures); for
    unrecognized messages long digit runs (OTP codes, numbers) are redacted. Clearly
    identified non-payment messages are not stored.
    """
    __tablename__ = "device_messages"

    device_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("devices.id", ondelete="RESTRICT"), index=True
    )
    sender: Mapped[str | None] = mapped_column(String(50))
    body: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    dedupe_hash: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[MessageStatus] = mapped_column(
        Enum(MessageStatus, native_enum=False, length=20), index=True
    )
    provider: Mapped[str | None] = mapped_column(String(30))
    detail: Mapped[str | None] = mapped_column(Text)
    bank_transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("bank_transactions.id", ondelete="SET NULL")
    )
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("admin_users.id", ondelete="SET NULL")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
