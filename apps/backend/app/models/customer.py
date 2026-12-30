from sqlalchemy import BigInteger, Boolean, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import TimestampMixin, UUIDPKMixin


class Customer(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "customers"

    full_name: Mapped[str] = mapped_column(String(150))
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, unique=True, index=True)
    telegram_username: Mapped[str | None] = mapped_column(String(64))
    phone: Mapped[str | None] = mapped_column(String(20), unique=True, index=True)
    bep20_address: Mapped[str | None] = mapped_column(String(42))
    polygon_address: Mapped[str | None] = mapped_column(String(42))
    email: Mapped[str | None] = mapped_column(String(255), unique=True)
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False)
    new_product_notifications_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    orders = relationship("Order", back_populates="customer")