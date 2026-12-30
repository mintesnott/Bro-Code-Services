import uuid
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_serializer, model_validator


class InputField(BaseModel):
    """One thing the customer must provide when ordering (phone number, username...)."""
    key: str
    label: str
    required: bool = True
    type: str = "text"


# ---------- Categories ----------
class CategoryCreate(BaseModel):
    parent_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=120)
    slug: str | None = Field(default=None, max_length=160)  # auto-generated if omitted
    description: str | None = None
    image_url: str | None = None
    sort_order: int = 0
    is_active: bool = True


class CategoryUpdate(BaseModel):
    parent_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=120)
    slug: str | None = Field(default=None, max_length=160)
    description: str | None = None
    image_url: str | None = None
    sort_order: int | None = None
    is_active: bool | None = None


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    slug: str
    description: str | None
    image_url: str | None
    sort_order: int
    is_active: bool


# ---------- Products ----------
class ProductCreate(BaseModel):
    category_id: uuid.UUID
    name: str = Field(min_length=1, max_length=150)
    description: str | None = None
    price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    cost_price: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    pricing_mode: str = Field(default="fixed", pattern="^(fixed|mobile_card|usdt)$")
    usdt_rate: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=6)
    discount_percent: Decimal = Field(default=Decimal("20.00"), ge=0, lt=100, max_digits=5, decimal_places=2)
    currency: str = Field(default="ETB", min_length=3, max_length=3)

    details: dict | None = None
    input_fields: list[InputField] | None = None
    sort_order: int = 0
    is_active: bool = True
    stock_quantity: Decimal = Field(
        default=Decimal(0), ge=0, max_digits=18, decimal_places=6
    )

    @model_validator(mode="after")
    def _validate_product_pricing(self):
        if self.pricing_mode == "usdt":
            if self.price is not None or self.cost_price is not None:
                raise ValueError("USDT products must not have a fixed price or cost price")
            if self.usdt_rate is None or self.currency != "ETB":
                raise ValueError("USDT products require a positive ETB-per-USDT rate")
            if self.discount_percent != 0:
                raise ValueError("USDT products cannot have product discounts")
        elif self.pricing_mode == "mobile_card":
            if self.price is None:
                raise ValueError("Mobile Cards require a price")
            if self.currency != "ETB":
                raise ValueError("Mobile Cards must use ETB")
            if self.cost_price is not None or self.usdt_rate is not None:
                raise ValueError("Mobile Cards do not use a cost price or USDT rate")
        else:
            if self.price is None or self.cost_price is None:
                raise ValueError("Fixed-price products require a price and cost price")
            if self.usdt_rate is not None:
                raise ValueError("Fixed-price products cannot have a USDT rate")
        return self


class ProductUpdate(BaseModel):
    category_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = None
    price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    cost_price: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    pricing_mode: str | None = Field(default=None, pattern="^(fixed|mobile_card|usdt)$")
    usdt_rate: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=6)
    discount_percent: Decimal | None = Field(default=None, ge=0, lt=100, max_digits=5, decimal_places=2)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    details: dict | None = None
    input_fields: list[InputField] | None = None
    sort_order: int | None = None
    is_active: bool | None = None
    stock_quantity: Decimal | None = Field(
        default=None, ge=0, max_digits=18, decimal_places=6
    )


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category_id: uuid.UUID
    name: str
    description: str | None
    price: Decimal | None
    cost_price: Decimal | None
    usdt_rate: Decimal | None
    currency: str
    details: dict | None
    input_fields: list[dict] | None
    sort_order: int
    is_active: bool
    pricing_mode: str
    discount_percent: Decimal
    stock_quantity: Decimal
    reserved_quantity: Decimal
    available_quantity: Decimal

    @model_serializer(mode="wrap")
    def serialize_inventory(self, handler):
        data = handler(self)
        if self.pricing_mode != "usdt":
            for field in (
                "stock_quantity",
                "reserved_quantity",
                "available_quantity",
            ):
                data[field] = int(getattr(self, field))
        return data


class ProductPublicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category_id: uuid.UUID
    name: str
    description: str | None
    price: Decimal | None
    pricing_mode: str
    usdt_rate: Decimal | None
    discount_percent: Decimal
    currency: str
    details: dict | None
    input_fields: list[dict] | None
    sort_order: int
    is_active: bool
    available_quantity: Decimal


class CategoryDetail(CategoryOut):
    children: list[CategoryOut]
    products: list[ProductPublicOut]