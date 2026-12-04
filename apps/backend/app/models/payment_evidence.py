import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class PaymentProvider(str, enum.Enum):
    CBE_BANK = "cbe_bank"
    CBE_BIRR = "cbe_birr"
    TELEBIRR = "telebirr"


class PaymentEvidenceSource(str, enum.Enum):
    CUSTOMER_LINK = "customer_link"
    MANUAL = "manual"


class PaymentEvidenceStatus(str, enum.Enum):
    PENDING = "pending"
    VERIFIED = "verified"
    FAILED = "failed"
    REVIEW_REQUIRED = "review_required"


class PaymentTransactionReferenceSource(str, enum.Enum):
    DEVICE_SMS = "device_sms"
    PROVIDER_RECEIPT = "provider_receipt"
    MANUAL_REVIEW = "manual_review"


class PaymentTransactionReference(UUIDPKMixin, TimestampMixin, Base):
    """Provider-specific reference trusted as an alias of a canonical transaction."""

    __tablename__ = "payment_transaction_references"
    __table_args__ = (
        UniqueConstraint(
            "provider",
            "normalized_reference",
            name="uq_payment_transaction_reference_provider_reference",
        ),
        Index(
            "ix_payment_transaction_references_identity_id",
            "transaction_identity_id",
        ),
    )

    transaction_identity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("payment_transaction_identities.id", ondelete="CASCADE"),
        nullable=False,
    )
    provider: Mapped[PaymentProvider] = mapped_column(
        Enum(PaymentProvider, native_enum=False, length=20),
        nullable=False,
    )
    normalized_reference: Mapped[str] = mapped_column(String(100), nullable=False)
    source: Mapped[PaymentTransactionReferenceSource] = mapped_column(
        Enum(PaymentTransactionReferenceSource, native_enum=False, length=20),
        nullable=False,
    )


class PaymentTransactionIdentity(UUIDPKMixin, TimestampMixin, Base):
    """Canonical provider transaction identity shared by all payment workflows."""

    __tablename__ = "payment_transaction_identities"
    __table_args__ = (
        UniqueConstraint(
            "provider",
            "normalized_reference",
            name="uq_payment_transaction_identity_provider_reference",
        ),
        CheckConstraint(
            "payment_id IS NULL OR wallet_deposit_id IS NULL",
            name="ck_payment_transaction_identity_single_target",
        ),
    )

    provider: Mapped[PaymentProvider] = mapped_column(
        Enum(PaymentProvider, native_enum=False, length=20),
        nullable=False,
    )
    normalized_reference: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="ETB",
        server_default="ETB",
    )
    recipient_account: Mapped[str | None] = mapped_column(String(100))
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # An identity may be unallocated, or allocated to exactly one funding target.
    payment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("payments.id", ondelete="SET NULL"),
        unique=True,
    )
    wallet_deposit_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("wallet_deposits.id", ondelete="SET NULL"),
        unique=True,
    )


class PaymentEvidence(UUIDPKMixin, TimestampMixin, Base):
    """Customer-submitted or manually recorded evidence, separate from device SMS."""

    __tablename__ = "payment_evidence"
    __table_args__ = (
        CheckConstraint(
            "(payment_id IS NOT NULL AND wallet_deposit_id IS NULL) OR "
            "(payment_id IS NULL AND wallet_deposit_id IS NOT NULL)",
            name="ck_payment_evidence_exactly_one_target",
        ),
        Index(
            "uq_payment_evidence_current_payment",
            "payment_id",
            unique=True,
            postgresql_where=text("is_current IS TRUE AND source = 'CUSTOMER_LINK'"),
        ),
        Index(
            "uq_payment_evidence_current_wallet_deposit",
            "wallet_deposit_id",
            unique=True,
            postgresql_where=text("is_current IS TRUE AND source = 'CUSTOMER_LINK'"),
        ),
    )

    payment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("payments.id", ondelete="CASCADE"),
    )
    wallet_deposit_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("wallet_deposits.id", ondelete="CASCADE"),
    )
    transaction_identity_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("payment_transaction_identities.id", ondelete="SET NULL"),
        index=True,
    )

    source: Mapped[PaymentEvidenceSource] = mapped_column(
        Enum(PaymentEvidenceSource, native_enum=False, length=20),
        nullable=False,
        default=PaymentEvidenceSource.CUSTOMER_LINK,
        server_default=PaymentEvidenceSource.CUSTOMER_LINK.name,
    )
    provider: Mapped[PaymentProvider] = mapped_column(
        Enum(PaymentProvider, native_enum=False, length=20),
        nullable=False,
    )
    submitted_url: Mapped[str | None] = mapped_column(String(500))
    normalized_reference: Mapped[str | None] = mapped_column(String(100))

    verification_status: Mapped[PaymentEvidenceStatus] = mapped_column(
        Enum(PaymentEvidenceStatus, native_enum=False, length=20),
        nullable=False,
        default=PaymentEvidenceStatus.PENDING,
        server_default=PaymentEvidenceStatus.PENDING.name,
        index=True,
    )
    verified_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    verified_currency: Mapped[str | None] = mapped_column(String(3))
    verified_recipient: Mapped[str | None] = mapped_column(String(150))
    verified_occurred_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    verification_details: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    review_reason: Mapped[str | None] = mapped_column(Text)

    is_current: Mapped[bool] = mapped_column(
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
