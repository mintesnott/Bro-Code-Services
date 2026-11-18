import uuid

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import DbSession
from app.models import Category, Product
from app.schemas.catalog import CategoryDetail, CategoryOut, ProductPublicOut
from app.services.catalog import category_chain_active

router = APIRouter(prefix="/catalog", tags=["catalog"])


async def _detail(db, category: Category) -> CategoryDetail:
    children = (await db.scalars(
        select(Category)
        .where(Category.parent_id == category.id, Category.is_active.is_(True))
        .order_by(Category.sort_order, Category.name)
    )).all()
    products = (await db.scalars(
        select(Product)
        .where(Product.category_id == category.id, Product.is_active.is_(True))
        .order_by(Product.sort_order, Product.price)
    )).all()
    return CategoryDetail(
        **CategoryOut.model_validate(category).model_dump(),
        children=[CategoryOut.model_validate(c) for c in children],
        products=[ProductPublicOut.model_validate(p) for p in products],
    )


@router.get("/categories", response_model=list[CategoryOut])
async def top_level_categories(db: DbSession):
    stmt = (
        select(Category)
        .where(Category.parent_id.is_(None), Category.is_active.is_(True))
        .order_by(Category.sort_order, Category.name)
    )
    return (await db.scalars(stmt)).all()


@router.get("/categories/{slug}", response_model=CategoryDetail)
async def category_detail(slug: str, db: DbSession):
    category = await db.scalar(
        select(Category).where(Category.slug == slug, Category.is_active.is_(True))
    )
    if not category or not await category_chain_active(db, category.id):
        raise HTTPException(404, "Category not found")
    return await _detail(db, category)


@router.get("/category-by-id/{category_id}", response_model=CategoryDetail)
async def category_by_id(category_id: uuid.UUID, db: DbSession):
    """Same as by slug; the Telegram bot navigates by id because button data is limited to 64 bytes."""
    category = await db.get(Category, category_id)
    if not category or not category.is_active or not await category_chain_active(db, category.id):
        raise HTTPException(404, "Category not found")
    return await _detail(db, category)


@router.get("/products/{product_id}", response_model=ProductPublicOut)
async def product_detail(product_id: uuid.UUID, db: DbSession):
    product = await db.get(Product, product_id)
    if not product or not product.is_active or not await category_chain_active(db, product.category_id):
        raise HTTPException(404, "Product not found")
    return product
