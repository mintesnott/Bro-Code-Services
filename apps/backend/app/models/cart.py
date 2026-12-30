import uuid
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class Cart(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "carts"

    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("customers.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )

    customer = relationship("Customer")
    items = relationship(
        "CartItem",
        back_populates="cart",
        cascade="all, delete-orphan",
        order_by="CartItem.created_at",
    )


class CartItem(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        CheckConstraint(
            "face_value IS NULL OR face_value >= 50",
            name="ck_cart_items_face_value_minimum",
        ),
        CheckConstraint(
            "usdt_amount IS NULL OR (usdt_amount >= 1 AND quantity = 1 AND face_value IS NULL)",
            name="ck_cart_items_usdt_amount_valid",
        ),
    )

    cart_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("carts.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("products.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    face_value: Mapped[int | None] = mapped_column(Integer, nullable=True)
    usdt_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 6), nullable=True
    )
    customer_input: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )
    is_gift: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    recipient_data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    cart = relationship("Cart", back_populates="items")
    product = relationship("Product")


class SavedRecipient(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "saved_recipients"

    customer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("customers.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    label: Mapped[str] = mapped_column(String(80), nullable=False)
    recipient_data: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )

    customer = relationship("Customer")
