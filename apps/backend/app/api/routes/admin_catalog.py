import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select

from app.api.deps import DbSession, require_permission
from app.core.permissions import Permission
from app.models import CartItem, Category, OrderItem, Product
from app.schemas.catalog import (
    CategoryCreate,
    CategoryOut,
    CategoryUpdate,
    ProductCreate,
    ProductOut,
    ProductUpdate,
)
from app.services.catalog import build_slug, creates_cycle, slug_taken
from app.services.product_notifications import (
    BACK_IN_STOCK,
    NEW_PRODUCT,
    record_product_notification_event,
)

router = APIRouter(
    prefix="/admin",
    tags=["admin: catalog"],
    dependencies=[
        Depends(require_permission(Permission.CATALOG_MANAGE))
    ],
)


def _validate_stock_precision(
    *,
    pricing_mode: str,
    stock_quantity,
) -> None:
    if (
        pricing_mode != "usdt"
        and stock_quantity != stock_quantity.to_integral_value()
    ):
        raise HTTPException(
            422,
            "Fixed-price and Mobile Card stock quantities must be whole numbers.",
        )


def _validate_product_pricing(
    *,
    pricing_mode: str,
    currency: str,
    price,
    cost_price,
    usdt_rate,
    discount_percent,
    category_slug: str,
) -> None:
    if pricing_mode == "usdt":
        if category_slug != "usdt":
            raise HTTPException(
                422, "USDT pricing is only allowed in the 'usdt' category."
            )
        if currency != "ETB":
            raise HTTPException(422, "USDT products must use ETB.")
        if price is not None or cost_price is not None:
            raise HTTPException(
                422, "USDT products cannot have a fixed selling or cost price."
            )
        if usdt_rate is None or usdt_rate <= 0:
            raise HTTPException(
                422, "USDT products require a positive ETB-per-USDT rate."
            )
        if discount_percent != 0:
            raise HTTPException(
                422, "Discounts are not supported for USDT products."
            )
        return

    if usdt_rate is not None:
        raise HTTPException(
            422, "Only USDT products can have a USDT rate."
        )

    if pricing_mode == "mobile_card":
        if currency != "ETB":
            raise HTTPException(422, "Mobile Cards must use ETB")
        if price is None:
            raise HTTPException(422, "Mobile Cards require a price.")
        if cost_price is not None:
            raise HTTPException(
                422, "Mobile Cards do not use a fixed cost price"
            )
        return

    if price is None:
        raise HTTPException(422, "Fixed-price products require a selling price.")
    if cost_price is None:
        raise HTTPException(422, "Fixed-price products require a cost price.")


# --------------------------------------------------
# Categories
# --------------------------------------------------

@router.post(
    "/categories",
    response_model=CategoryOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_category(payload: CategoryCreate, db: DbSession):

    if payload.parent_id and not await db.get(Category, payload.parent_id):
        raise HTTPException(404, "Parent category not found")

    slug = payload.slug or await build_slug(
        db,
        payload.name,
        payload.parent_id,
    )

    if await slug_taken(db, slug):
        raise HTTPException(
            409,
            f"Slug '{slug}' already exists; provide a different slug",
        )

    category = Category(
        **payload.model_dump(exclude={"slug"}),
        slug=slug,
    )

    db.add(category)
    await db.commit()
    await db.refresh(category)

    return category


@router.get(
    "/categories",
    response_model=list[CategoryOut],
)
async def list_categories(
    db: DbSession,
    parent_id: uuid.UUID | None = None,
):

    stmt = select(Category).order_by(
        Category.sort_order,
        Category.name,
    )

    if parent_id:
        stmt = stmt.where(Category.parent_id == parent_id)

    return (await db.scalars(stmt)).all()


@router.patch(
    "/categories/{category_id}",
    response_model=CategoryOut,
)
async def update_category(
    category_id: uuid.UUID,
    payload: CategoryUpdate,
    db: DbSession,
):

    category = await db.get(Category, category_id)

    if not category:
        raise HTTPException(404, "Category not found")

    data = payload.model_dump(exclude_unset=True)

    if data.get("parent_id"):
        if not await db.get(Category, data["parent_id"]):
            raise HTTPException(404, "Parent category not found")

        if await creates_cycle(db, category.id, data["parent_id"]):
            raise HTTPException(
                400,
                "A category cannot be placed inside itself",
            )

    if data.get("slug") and await slug_taken(
        db,
        data["slug"],
        exclude_id=category.id,
    ):
        raise HTTPException(
            409,
            f"Slug '{data['slug']}' already exists",
        )

    for field, value in data.items():
        setattr(category, field, value)

    await db.commit()
    await db.refresh(category)

    return category


@router.delete(
    "/categories/{category_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_category(
    category_id: uuid.UUID,
    db: DbSession,
):

    category = await db.get(Category, category_id)

    if not category:
        raise HTTPException(404, "Category not found")

    children = await db.scalar(
        select(func.count())
        .select_from(Category)
        .where(Category.parent_id == category_id)
    )

    products = await db.scalar(
        select(func.count())
        .select_from(Product)
        .where(Product.category_id == category_id)
    )

    if children or products:
        raise HTTPException(
            409,
            f"Category has {children} sub-categories and {products} products. "
            "Deactivate it instead (PATCH is_active=false); "
            "deletion is only for empty categories.",
        )

    await db.delete(category)
    await db.commit()

    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --------------------------------------------------
# Products
# --------------------------------------------------

@router.post(
    "/products",
    response_model=ProductOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_product(
    payload: ProductCreate,
    db: DbSession,
):

    category = await db.get(Category, payload.category_id)
    if not category:
        raise HTTPException(404, "Category not found")

    _validate_product_pricing(
        pricing_mode=payload.pricing_mode,
        currency=payload.currency,
        price=payload.price,
        cost_price=payload.cost_price,
        usdt_rate=payload.usdt_rate,
        discount_percent=payload.discount_percent,
        category_slug=category.slug,
    )

    _validate_stock_precision(
        pricing_mode=payload.pricing_mode,
        stock_quantity=payload.stock_quantity,
    )

    product = Product(**payload.model_dump())

    db.add(product)
    await db.flush()
    if product.is_active and product.available_quantity > 0:
        await record_product_notification_event(db, product, NEW_PRODUCT)
    await db.commit()
    await db.refresh(product)

    return product


@router.get(
    "/products",
    response_model=list[ProductOut],
)
async def list_products(
    db: DbSession,
    category_id: uuid.UUID | None = None,
):

    stmt = select(Product).order_by(
        Product.sort_order,
        Product.name,
    )

    if category_id:
        stmt = stmt.where(Product.category_id == category_id)

    return (await db.scalars(stmt)).all()


@router.patch(
    "/products/{product_id}",
    response_model=ProductOut,
)
async def update_product(
    product_id: uuid.UUID,
    payload: ProductUpdate,
    db: DbSession,
):

    product = await db.scalar(
        select(Product)
        .where(Product.id == product_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if not product:
        raise HTTPException(404, "Product not found")

    previous_available_quantity = product.available_quantity
    data = payload.model_dump(exclude_unset=True)

    pricing_fields = {
        "pricing_mode",
        "currency",
        "price",
        "cost_price",
        "usdt_rate",
        "discount_percent",
        "category_id",
    }
    if pricing_fields.intersection(data):
        effective_category_id = data.get("category_id", product.category_id)
        category = await db.get(Category, effective_category_id)
        if not category:
            raise HTTPException(404, "Category not found")

        _validate_product_pricing(
            pricing_mode=data.get("pricing_mode", product.pricing_mode),
            currency=data.get("currency", product.currency),
            price=data.get("price", product.price),
            cost_price=data.get("cost_price", product.cost_price),
            usdt_rate=data.get("usdt_rate", product.usdt_rate),
            discount_percent=data.get(
                "discount_percent", product.discount_percent
            ),
            category_slug=category.slug,
        )

    if data.get("pricing_mode", product.pricing_mode) != product.pricing_mode:
        carted = await db.scalar(
            select(func.count())
            .select_from(CartItem)
            .where(CartItem.product_id == product_id)
        )
        ordered = await db.scalar(
            select(func.count())
            .select_from(OrderItem)
            .where(OrderItem.product_id == product_id)
        )
        if carted or ordered:
            raise HTTPException(
                409,
                "Pricing mode cannot be changed while the product has cart items or order history.",
            )

    if "stock_quantity" in data and data["stock_quantity"] is None:
        raise HTTPException(422, "stock_quantity cannot be null")

    _validate_stock_precision(
        pricing_mode=data.get("pricing_mode", product.pricing_mode),
        stock_quantity=data.get("stock_quantity", product.stock_quantity),
    )

    if (
        "stock_quantity" in data
        and data["stock_quantity"] < product.reserved_quantity
    ):
        raise HTTPException(
            409,
            f"Stock cannot be lower than currently reserved quantity "
            f"({product.reserved_quantity}).",
        )

    for field, value in data.items():
        setattr(product, field, value)

    if (
        previous_available_quantity == 0
        and product.available_quantity > 0
        and product.is_active
    ):
        await record_product_notification_event(db, product, BACK_IN_STOCK)

    await db.commit()
    await db.refresh(product)

    return product


@router.delete(
    "/products/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_product(
    product_id: uuid.UUID,
    db: DbSession,
):

    product = await db.get(Product, product_id)

    if not product:
        raise HTTPException(404, "Product not found")

    ordered = await db.scalar(
        select(func.count())
        .select_from(OrderItem)
        .where(OrderItem.product_id == product_id)
    )

    if ordered:
        raise HTTPException(
            409,
            "This product has order history. "
            "Deactivate it instead (PATCH is_active=false).",
        )

    await db.delete(product)
    await db.commit()

    return Response(status_code=status.HTTP_204_NO_CONTENT)