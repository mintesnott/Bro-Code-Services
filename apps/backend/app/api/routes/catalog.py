import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import DbSession
from app.models import Category, Product
from app.schemas.catalog import CategoryDetail, CategoryOut, ProductOut
from app.services.catalog import category_chain_active

router = APIRouter(prefix="/catalog", tags=["catalog"])


# --------------------------------------------------
# Public Categories
# --------------------------------------------------

@router.get("/categories", response_model=list[CategoryOut])
async def top_level_categories(db: DbSession):

    stmt = (
        select(Category)
        .where(
            Category.parent_id.is_(None),
            Category.is_active.is_(True),
        )
        .order_by(Category.sort_order, Category.name)
    )

    return (await db.scalars(stmt)).all()


@router.get("/categories/{slug}", response_model=CategoryDetail)
async def category_detail(slug: str, db: DbSession):

    category = await db.scalar(
        select(Category).where(
            Category.slug == slug,
            Category.is_active.is_(True),
        )
    )

    if not category:
        raise HTTPException(404, "Category not found")

    # Check whether this category and all its ancestors are active.
    if not await category_chain_active(db, category.id):
        raise HTTPException(404, "Category not found")

    # Get active immediate subcategories.
    children = (
        await db.scalars(
            select(Category)
            .where(
                Category.parent_id == category.id,
                Category.is_active.is_(True),
            )
            .order_by(Category.sort_order, Category.name)
        )
    ).all()

    # Get active products belonging to this category.
    products = (
        await db.scalars(
            select(Product)
            .where(
                Product.category_id == category.id,
                Product.is_active.is_(True),
            )
            .order_by(Product.sort_order, Product.price)
        )
    ).all()

    return CategoryDetail(
        **CategoryOut.model_validate(category).model_dump(),
        children=[
            CategoryOut.model_validate(child)
            for child in children
        ],
        products=[
            ProductOut.model_validate(product)
            for product in products
        ],
    )


# --------------------------------------------------
# Public Products
# --------------------------------------------------

@router.get("/products/{product_id}", response_model=ProductOut)
async def product_detail(
    product_id: uuid.UUID,
    db: DbSession,
):

    product = await db.get(Product, product_id)

    if (
        not product
        or not product.is_active
        or not await category_chain_active(db, product.category_id)
    ):
        raise HTTPException(404, "Product not found")

    return product