import uuid
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class Category(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "categories"

    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("categories.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String(500))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    parent = relationship("Category", back_populates="children", remote_side="Category.id")
    children = relationship("Category", back_populates="parent")
    products = relationship("Product", back_populates="category")


class Product(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "products"

    __table_args__ = (
        CheckConstraint("stock_quantity >= 0", name="ck_products_stock_quantity_nonnegative"),
        CheckConstraint("reserved_quantity >= 0", name="ck_products_reserved_quantity_nonnegative"),
        CheckConstraint("reserved_quantity <= stock_quantity", name="ck_products_reserved_not_above_stock"),
        CheckConstraint("cost_price IS NULL OR cost_price >= 0", name="ck_products_cost_price_nonnegative"),
        CheckConstraint("pricing_mode IN ('fixed', 'mobile_card', 'usdt')", name="ck_products_pricing_mode"),
        CheckConstraint("discount_percent >= 0 AND discount_percent < 100", name="ck_products_discount_percent"),
        CheckConstraint(
            "(pricing_mode = 'usdt' AND price IS NULL AND usdt_rate IS NOT NULL "
            "AND usdt_rate > 0 AND cost_price IS NULL AND currency = 'ETB' "
            "AND discount_percent = 0) OR "
            "(pricing_mode IN ('fixed', 'mobile_card') AND price IS NOT NULL "
            "AND usdt_rate IS NULL)",
            name="ck_products_pricing_fields_consistent",
        ),
    )

    category_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("categories.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(Text)
    price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    cost_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    usdt_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    pricing_mode: Mapped[str] = mapped_column(
        String(20), nullable=False, default="fixed", server_default="fixed"
    )
    discount_percent: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
        default=Decimal("20.00"),
        server_default="20.00",
    )
    currency: Mapped[str] = mapped_column(String(3), default="ETB")
    details: Mapped[dict | None] = mapped_column(JSONB)       # e.g. {"data": "1GB", "validity": "24h"}
    input_fields: Mapped[list | None] = mapped_column(JSONB)  # what the customer must provide
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    stock_quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), nullable=False, default=Decimal(0)
    )
    reserved_quantity: Mapped[Decimal] = mapped_column(
        Numeric(18, 6), nullable=False, default=Decimal(0)
    )

    @property
    def available_quantity(self) -> Decimal:
        return self.stock_quantity - self.reserved_quantity

    category = relationship("Category", back_populates="products")
