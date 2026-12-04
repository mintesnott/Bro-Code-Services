import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin
from app.models.payment import PaymentMethod


class BankTransactionStatus(str, enum.Enum):
    UNMATCHED = "unmatched"
    REVIEW = "review"    # linked to a payment as a candidate, awaiting admin decision
    MATCHED = "matched"
    IGNORED = "ignored"  # admin dismissed (unrelated deposit, etc.)


class ReceivingAccount(UUIDPKMixin, TimestampMixin, Base):
    """An account customers are told to pay into."""
    __tablename__ = "receiving_accounts"

    method: Mapped[PaymentMethod] = mapped_column(Enum(PaymentMethod, native_enum=False, length=20))
    label: Mapped[str] = mapped_column(String(100))
    account_name: Mapped[str] = mapped_column(String(150))
    account_number: Mapped[str] = mapped_column(String(50))
    instructions: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Device(UUIDPKMixin, TimestampMixin, Base):
    """An Android phone that forwards bank/Telebirr notifications."""
    __tablename__ = "devices"

    name: Mapped[str] = mapped_column(String(100))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    receiving_account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("receiving_accounts.id", ondelete="SET NULL")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BankTransaction(UUIDPKMixin, TimestampMixin, Base):
    """A transaction notification received independently via a device. Never customer-supplied."""
    __tablename__ = "bank_transactions"
    __table_args__ = (
        UniqueConstraint("method", "reference", name="uq_bank_tx_method_reference"),
        UniqueConstraint(
            "wallet_deposit_id",
            name="uq_bank_transactions_wallet_deposit_id",
        ),
        CheckConstraint(
            "payment_id IS NULL OR wallet_deposit_id IS NULL",
            name="ck_bank_transaction_single_funding_target",
        ),
        UniqueConstraint(
            "transaction_identity_id",
            name="uq_bank_transactions_transaction_identity_id",
        ),
    )

    device_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("devices.id", ondelete="RESTRICT"), index=True
    )
    receiving_account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("receiving_accounts.id", ondelete="SET NULL")
    )
    method: Mapped[PaymentMethod] = mapped_column(Enum(PaymentMethod, native_enum=False, length=20))
    reference: Mapped[str] = mapped_column(String(100))  # normalized
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3), default="ETB")
    sender_name: Mapped[str | None] = mapped_column(String(150))
    sender_phone: Mapped[str | None] = mapped_column(String(20))
    sender_account_hint: Mapped[str | None] = mapped_column(String(50))  # masked, e.g. "1**7537"
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # when the phone got the SMS
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # time printed in the SMS
    raw_message: Mapped[str] = mapped_column(Text)

    # Server-side evidence obtained from the CBE receipt service.
    source_receipt_id: Mapped[str | None] = mapped_column(String(100))
    cbe_status: Mapped[str | None] = mapped_column(String(30))
    cbe_verified: Mapped[bool | None] = mapped_column(Boolean)
    cbe_recipient_matches: Mapped[bool | None] = mapped_column(Boolean)
    cbe_credit_account_hint: Mapped[str | None] = mapped_column(String(50))

    status: Mapped[BankTransactionStatus] = mapped_column(
        Enum(BankTransactionStatus, native_enum=False, length=20),
        default=BankTransactionStatus.UNMATCHED,
        index=True,
    )
    # unique: one transaction can never pay two payments (database-level backstop)
    payment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("payments.id", ondelete="SET NULL"), unique=True
    )
    wallet_deposit_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey(
            "wallet_deposits.id",
            ondelete="SET NULL",
            name="fk_bank_transactions_wallet_deposit_id_wallet_deposits",
        ),
    )
    transaction_identity_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey(
            "payment_transaction_identities.id",
            ondelete="SET NULL",
            name="fk_bank_transactions_transaction_identity_id",
        ),
    )
    matched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    admin_note: Mapped[str | None] = mapped_column(Text)
