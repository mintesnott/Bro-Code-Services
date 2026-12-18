import uuid
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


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
    price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    cost_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    currency: str = Field(default="ETB", min_length=3, max_length=3)
    details: dict | None = None
    input_fields: list[InputField] | None = None
    sort_order: int = 0
    is_active: bool = True
    stock_quantity: int = Field(default=0, ge=0)


class ProductUpdate(BaseModel):
    category_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = None
    price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    cost_price: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    details: dict | None = None
    input_fields: list[InputField] | None = None
    sort_order: int | None = None
    is_active: bool | None = None
    stock_quantity: int | None = Field(default=None, ge=0)


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category_id: uuid.UUID
    name: str
    description: str | None
    price: Decimal
    cost_price: Decimal | None
    currency: str
    details: dict | None
    input_fields: list[dict] | None
    sort_order: int
    is_active: bool
    stock_quantity: int
    reserved_quantity: int
    available_quantity: int


class ProductPublicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category_id: uuid.UUID
    name: str
    description: str | None
    price: Decimal
    currency: str
    details: dict | None
    input_fields: list[dict] | None
    sort_order: int
    is_active: bool
    available_quantity: int


class CategoryDetail(CategoryOut):
    children: list[CategoryOut]
    products: list[ProductPublicOut]