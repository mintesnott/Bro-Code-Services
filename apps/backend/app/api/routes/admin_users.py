import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import Permission
from app.core.security import hash_password
from app.models import AdminUser
from app.schemas.admin import AdminCreate, AdminDetail, AdminUpdate

router = APIRouter(
    prefix="/admin/users",
    tags=["admin: users"],
    dependencies=[Depends(require_permission(Permission.ADMINS_MANAGE))],
)


@router.post("", response_model=AdminDetail, status_code=201)
async def create_admin(payload: AdminCreate, db: DbSession):
    email = payload.email.lower()
    if await db.scalar(select(AdminUser.id).where(AdminUser.email == email)):
        raise HTTPException(409, "An admin with that email already exists")
    admin = AdminUser(
        email=email, full_name=payload.full_name,
        password_hash=hash_password(payload.password), role=payload.role.value,
    )
    db.add(admin)
    await db.commit()
    await db.refresh(admin)
    return admin


@router.get("", response_model=list[AdminDetail])
async def list_admins(db: DbSession):
    return (await db.scalars(select(AdminUser).order_by(AdminUser.created_at))).all()


@router.patch("/{admin_id}", response_model=AdminDetail)
async def update_admin(admin_id: uuid.UUID, payload: AdminUpdate, actor: CurrentAdmin, db: DbSession):
    target = await db.get(AdminUser, admin_id)
    if not target:
        raise HTTPException(404, "Admin not found")
    data = payload.model_dump(exclude_unset=True)

    if target.id == actor.id and ("role" in data or "is_active" in data):
        # Also guarantees at least one active super_admin always remains.
        raise HTTPException(400, "You cannot change your own role or active status")

    if "role" in data:
        data["role"] = data["role"].value
    if "password" in data:
        target.password_hash = hash_password(data.pop("password"))
    for field, value in data.items():
        setattr(target, field, value)
    await db.commit()
    await db.refresh(target)
    return target