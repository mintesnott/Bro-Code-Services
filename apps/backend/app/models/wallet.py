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
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin
from app.models.payment import PaymentMethod, VerificationMethod


class WalletDepositStatus(str, enum.Enum):
    PENDING = "pending"
    NEEDS_REVIEW = "needs_review"
    VERIFIED = "verified"
    REJECTED = "rejected"


class WalletTransactionType(str, enum.Enum):
    CREDIT = "credit"
    DEBIT = "debit"
    REFUND = "refund"
    ADJUSTMENT = "adjustment"


class WalletAccount(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "wallet_accounts"
    __table_args__ = (
        UniqueConstraint(
            "customer_id",
            "currency",
            name="uq_wallet_account_customer_currency",
        ),
        CheckConstraint(
            "balance >= 0",
            name="ck_wallet_account_balance_nonnegative",
        ),
    )

    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("customers.id", ondelete="RESTRICT"),
        index=True,
    )
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="ETB",
        server_default="ETB",
    )
    balance: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default="0.00",
    )


class WalletTransaction(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "wallet_transactions"
    __table_args__ = (
        CheckConstraint(
            "amount > 0",
            name="ck_wallet_transaction_amount_positive",
        ),
        CheckConstraint(
            "balance_after >= 0",
            name="ck_wallet_transaction_balance_after_nonnegative",
        ),
        Index(
            "ix_wallet_transactions_account_created",
            "wallet_account_id",
            "created_at",
        ),
        UniqueConstraint(
            "idempotency_key",
            name="uq_wallet_transaction_idempotency_key",
        ),
    )

    wallet_account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("wallet_accounts.id", ondelete="RESTRICT"),
        index=True,
    )
    transaction_type: Mapped[WalletTransactionType] = mapped_column(
        Enum(WalletTransactionType, native_enum=False, length=20),
        nullable=False,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    balance_after: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="ETB",
        server_default="ETB",
    )
    source_type: Mapped[str] = mapped_column(String(30), nullable=False)
    source_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    idempotency_key: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("admin_users.id", ondelete="SET NULL"),
    )


class WalletDeposit(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "wallet_deposits"
    __table_args__ = (
        CheckConstraint(
            "amount > 0",
            name="ck_wallet_deposit_amount_positive",
        ),
        Index(
            "ix_wallet_deposits_customer_status",
            "customer_id",
            "status",
        ),
        Index(
            "ix_wallet_deposits_status_created",
            "status",
            "created_at",
        ),
    )

    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("customers.id", ondelete="RESTRICT"),
        index=True,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="ETB",
        server_default="ETB",
    )
    method: Mapped[PaymentMethod] = mapped_column(
        Enum(PaymentMethod, native_enum=False, length=20),
        nullable=False,
    )
    status: Mapped[WalletDepositStatus] = mapped_column(
        Enum(WalletDepositStatus, native_enum=False, length=20),
        nullable=False,
        default=WalletDepositStatus.PENDING,
        server_default=WalletDepositStatus.PENDING.name,
        index=True,
    )
    receiving_account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("receiving_accounts.id", ondelete="SET NULL"),
    )
    claimed_reference: Mapped[str | None] = mapped_column(String(100))
    payer_name: Mapped[str | None] = mapped_column(String(150))
    payer_phone: Mapped[str | None] = mapped_column(String(20))
    payer_account: Mapped[str | None] = mapped_column(String(50))
    proof_url: Mapped[str | None] = mapped_column(String(500))

    verification_method: Mapped[VerificationMethod | None] = mapped_column(
        Enum(VerificationMethod, native_enum=False, length=20),
    )
    review_reason: Mapped[str | None] = mapped_column(Text)
    admin_note: Mapped[str | None] = mapped_column(Text)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("admin_users.id", ondelete="SET NULL"),
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
