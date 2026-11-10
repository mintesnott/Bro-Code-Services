import re
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Category


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


async def build_slug(db: AsyncSession, name: str, parent_id: uuid.UUID | None) -> str:
    """Child slugs include the parent's slug so 'Daily' under two parents never clashes."""
    base = slugify(name)
    if parent_id is None:
        return base
    parent = await db.get(Category, parent_id)
    return f"{parent.slug}-{base}" if parent else base


async def slug_taken(db: AsyncSession, slug: str, exclude_id: uuid.UUID | None = None) -> bool:
    stmt = select(Category.id).where(Category.slug == slug)
    if exclude_id:
        stmt = stmt.where(Category.id != exclude_id)
    return (await db.scalar(stmt)) is not None


async def creates_cycle(db: AsyncSession, category_id: uuid.UUID, new_parent_id: uuid.UUID) -> bool:
    """True if making new_parent_id the parent would put the category under itself."""
    current: uuid.UUID | None = new_parent_id
    while current is not None:
        if current == category_id:
            return True
        parent = await db.get(Category, current)
        current = parent.parent_id if parent else None
    return False

async def category_chain_active(db: AsyncSession, category_id: uuid.UUID) -> bool:
    """A category is only visible if it AND all its ancestors are active."""
    current: uuid.UUID | None = category_id
    for _ in range(50):  # depth guard
        if current is None:
            return True
        category = await db.get(Category, current)
        if category is None or not category.is_active:
            return False
        current = category.parent_id
    return False