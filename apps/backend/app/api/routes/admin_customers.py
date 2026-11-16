from fastapi import APIRouter, Depends, Query
from sqlalchemy import String, cast, or_, select

from app.api.deps import DbSession, require_permission
from app.core.permissions import Permission
from app.models import Customer
from app.schemas.order import CustomerOut

router = APIRouter(
    prefix="/admin/customers",
    tags=["admin: customers"],
    dependencies=[
        Depends(
            require_permission(
                Permission.SERVICE_TRANSACTIONS_MANAGE
            )
        )
    ],
)


@router.get("", response_model=list[CustomerOut])
async def search_customers(
    db: DbSession,
    search: str = Query(default="", max_length=100),
    limit: int = Query(default=20, ge=1, le=50),
):
    term = search.strip()

    if len(term) < 2:
        return []

    pattern = f"%{term}%"

    stmt = (
        select(Customer)
        .where(
            or_(
                Customer.full_name.ilike(pattern),
                Customer.telegram_username.ilike(pattern),
                Customer.phone.ilike(pattern),
                cast(Customer.telegram_id, String).ilike(pattern),
            )
        )
        .order_by(Customer.full_name.asc())
        .limit(limit)
    )

    customers = list((await db.scalars(stmt)).all())
    return [
        CustomerOut.model_validate(customer)
        for customer in customers
    ]
