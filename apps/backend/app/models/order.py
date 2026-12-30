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
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class OrderStatus(str, enum.Enum):

    PENDING_PAYMENT = "pending_payment"
    PAYMENT_SUBMITTED = "payment_submitted"
    PAID = "paid"
    PROCESSING = "processing"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    REFUNDED = "refunded"


class InventoryStatus(str, enum.Enum):
    NOT_APPLICABLE = "not_applicable"
    RESERVED = "reserved"
    COMMITTED = "committed"
    RELEASED = "released"



class FulfillmentStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    DELIVERED = "delivered"
    FAILED = "failed"


class Order(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "orders"

    order_number: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("customers.id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[OrderStatus] = mapped_column(
        Enum(OrderStatus, native_enum=False, length=20),
        default=OrderStatus.PENDING_PAYMENT,
        index=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    subtotal_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00")
    )
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))

    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    inventory_status: Mapped[InventoryStatus] = mapped_column(
        Enum(InventoryStatus, native_enum=False, length=20),
        default=InventoryStatus.NOT_APPLICABLE,
        nullable=False,
    )

    currency: Mapped[str] = mapped_column(String(3), default="ETB")
    notes: Mapped[str | None] = mapped_column(Text)

    customer = relationship("Customer", back_populates="orders")
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")
    payments = relationship("Payment", back_populates="order")

     


class OrderItem(UUIDPKMixin, Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint(
            "face_value IS NULL OR face_value >= 50",
            name="ck_order_items_face_value_minimum",
        ),
        CheckConstraint(
            "(usdt_amount IS NULL AND usdt_rate_snapshot IS NULL "
            "AND payable_etb_snapshot IS NULL) OR "
            "(usdt_amount IS NOT NULL AND usdt_amount >= 1 "
            "AND usdt_rate_snapshot IS NOT NULL AND usdt_rate_snapshot > 0 "
            "AND payable_etb_snapshot IS NOT NULL AND payable_etb_snapshot >= 1 "
            "AND quantity = 1 AND face_value IS NULL AND is_gift = false)",
            name="ck_order_items_usdt_snapshot_valid",
        ),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("products.id", ondelete="SET NULL")
    )
    # Snapshots: keep the order correct even if the admin later edits or deletes the product
    product_name: Mapped[str] = mapped_column(String(150))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    face_value: Mapped[int | None] = mapped_column(Integer, nullable=True)
    usdt_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 6), nullable=True
    )
    usdt_rate_snapshot: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 6), nullable=True
    )
    payable_etb_snapshot: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 0), nullable=True
    )
    discount_percent_snapshot: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2), nullable=True
    )
    buying_cost_snapshot: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    customer_input: Mapped[dict | None] = mapped_column(JSONB)
    is_gift: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    recipient_snapshot: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    fulfillment_status: Mapped[FulfillmentStatus] = mapped_column(
        Enum(FulfillmentStatus, native_enum=False, length=20),
        default=FulfillmentStatus.PENDING,
        server_default="PENDING",
        nullable=False,
        index=True,
    )

    order = relationship("Order", back_populates="items")
