from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import Permission
from app.schemas.service_transaction import (
    ServiceTransactionCreate,
    ServiceTransactionRecordOut,
)
from app.services.referrals import record_service_transaction

router = APIRouter(
    prefix="/admin/service-transactions",
    tags=["admin: service transactions"],
    dependencies=[
        Depends(
            require_permission(Permission.SERVICE_TRANSACTIONS_MANAGE)
        )
    ],
)


@router.post("", response_model=ServiceTransactionRecordOut, status_code=201)
async def create_service_transaction(
    payload: ServiceTransactionCreate,
    db: DbSession,
    admin: CurrentAdmin,
):
    try:
        transaction, qualified_count, rewards_issued = (
            await record_service_transaction(
                db,
                payload,
                admin.id,
            )
        )
        await db.commit()
        await db.refresh(transaction)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            409,
            "The service transaction conflicts with an existing record.",
        )

    return ServiceTransactionRecordOut(
        transaction=transaction,
        referrals_qualified=qualified_count,
        rewards_issued=rewards_issued,
    )
