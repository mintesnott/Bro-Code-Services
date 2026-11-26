import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class PaymentMethod(str, enum.Enum):
    TELEBIRR = "telebirr"
    CBE_BIRR = "cbe_birr"
    BANK_TRANSFER = "bank_transfer"  # CBE bank transfers; add a value here when another bank is supported
    WALLET = "wallet"


class PaymentStatus(str, enum.Enum):
    PENDING = "pending"            # claim submitted, waiting for matching evidence
    NEEDS_REVIEW = "needs_review"  # evidence found but something doesn't line up
    VERIFIED = "verified"
    REJECTED = "rejected"


class VerificationMethod(str, enum.Enum):
    AUTO = "auto"          # matched by the system
    MANUAL = "manual"      # admin confirmed against a bank transaction
    OVERRIDE = "override"  # admin approved with no bank evidence (super_admin only)


class Payment(UUIDPKMixin, TimestampMixin, Base):
    """What the CUSTOMER says happened. Never proof by itself."""
    __tablename__ = "payments"
    __table_args__ = (Index("ix_payments_method_reference", "method", "claimed_reference"),)

    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("orders.id", ondelete="RESTRICT"), index=True
    )
    method: Mapped[PaymentMethod] = mapped_column(Enum(PaymentMethod, native_enum=False, length=20))
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(PaymentStatus, native_enum=False, length=20),
        default=PaymentStatus.PENDING,
        index=True,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))  # EXPECTED amount, set by the server
    currency: Mapped[str] = mapped_column(String(3), default="ETB")
    receiving_account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("receiving_accounts.id", ondelete="SET NULL")
    )

    # Reference mode: the customer supplies a transaction id or receipt link (normalized here).
    # Identity mode (bank transfers whose SMS has no id): reference is empty and the customer
    # supplies the sender's account number and name instead.
    claimed_reference: Mapped[str | None] = mapped_column(String(100))
    payer_name: Mapped[str | None] = mapped_column(String(150))
    payer_phone: Mapped[str | None] = mapped_column(String(20))
    payer_account: Mapped[str | None] = mapped_column(String(50))
    proof_url: Mapped[str | None] = mapped_column(String(500))

    verification_method: Mapped[VerificationMethod | None] = mapped_column(
        Enum(VerificationMethod, native_enum=False, length=20)
    )
    review_reason: Mapped[str | None] = mapped_column(Text)  # system-generated explanation
    admin_note: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("admin_users.id", ondelete="SET NULL")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    order = relationship("Order", back_populates="payments")
