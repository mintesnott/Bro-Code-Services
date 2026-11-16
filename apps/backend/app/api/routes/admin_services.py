import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import Permission, has_permission
from app.models import Service
from app.schemas.service import ServiceCreate, ServiceOut, ServiceUpdate

router = APIRouter(
    prefix="/admin/services",
    tags=["admin: services"],
)


@router.post(
    "",
    response_model=ServiceOut,
    status_code=201,
    dependencies=[Depends(require_permission(Permission.SERVICES_MANAGE))],
)
async def create_service(payload: ServiceCreate, db: DbSession):
    name = payload.name.strip()
    if not name:
        raise HTTPException(422, "Service name cannot be empty")

    if await db.scalar(select(Service.id).where(Service.name == name)):
        raise HTTPException(409, "A service with that name already exists")

    service = Service(
        name=name,
        description=payload.description,
        sort_order=payload.sort_order,
        is_active=payload.is_active,
    )
    db.add(service)

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "A service with that name already exists")

    await db.refresh(service)
    return service


@router.get(
    "",
    response_model=list[ServiceOut],
    dependencies=[
        Depends(require_permission(Permission.SERVICE_TRANSACTIONS_MANAGE))
    ],
)
async def list_services(
    db: DbSession,
    admin: CurrentAdmin,
    include_inactive: bool = False,
):
    if include_inactive and not has_permission(
        admin.role, Permission.SERVICES_MANAGE
    ):
        raise HTTPException(403, "You do not have permission to view inactive services")

    stmt = select(Service).order_by(Service.sort_order, Service.name)

    if not include_inactive:
        stmt = stmt.where(Service.is_active.is_(True))

    return (await db.scalars(stmt)).all()


@router.patch(
    "/{service_id}",
    response_model=ServiceOut,
    dependencies=[Depends(require_permission(Permission.SERVICES_MANAGE))],
)
async def update_service(
    service_id: uuid.UUID,
    payload: ServiceUpdate,
    db: DbSession,
):
    service = await db.get(Service, service_id)
    if service is None:
        raise HTTPException(404, "Service not found")

    data = payload.model_dump(exclude_unset=True)

    if not data:
        raise HTTPException(422, "At least one field must be provided")

    if any(value is None for key, value in data.items() if key != "description"):
        raise HTTPException(422, "Required update fields cannot be null")

    if "name" in data:
        data["name"] = data["name"].strip()

        if not data["name"]:
            raise HTTPException(422, "Service name cannot be empty")

        duplicate = await db.scalar(
            select(Service.id).where(
                Service.name == data["name"],
                Service.id != service_id,
            )
        )

        if duplicate:
            raise HTTPException(409, "A service with that name already exists")

    for field, value in data.items():
        setattr(service, field, value)

    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "A service with that name already exists")

    await db.refresh(service)
    return service
