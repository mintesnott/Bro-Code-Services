import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import AdminRole, Permission
from app.core.security import hash_password
from app.models import AdminUser
from app.schemas.admin import AdminCreate, AdminDetail, AdminUpdate, PasswordReset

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


@router.post(
    "/{admin_id}/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def reset_admin_password(
    admin_id: uuid.UUID,
    payload: PasswordReset,
    actor: CurrentAdmin,
    db: DbSession,
):
    if admin_id == actor.id:
        raise HTTPException(
            status_code=400,
            detail="Use the change-password endpoint to change your own password",
        )

    target = await db.get(AdminUser, admin_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Admin not found")

    target.password_hash = hash_password(payload.new_password)
    target.token_version += 1

    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/{admin_id}", response_model=AdminDetail)
async def update_admin(
    admin_id: uuid.UUID,
    payload: AdminUpdate,
    actor: CurrentAdmin,
    db: DbSession,
):
    target = await db.get(AdminUser, admin_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Admin not found")

    data = payload.model_dump(exclude_unset=True)

    if any(value is None for value in data.values()):
        raise HTTPException(
            status_code=422,
            detail="Update fields cannot be null",
        )

    if target.id == actor.id and ("role" in data or "is_active" in data):
        raise HTTPException(
            status_code=400,
            detail="You cannot change your own role or active status",
        )

    removing_super_admin = (
        target.role == "super_admin"
        and target.is_active
        and (
            data.get("role", AdminRole.SUPER_ADMIN) != AdminRole.SUPER_ADMIN
            or data.get("is_active", True) is False
        )
    )

    if removing_super_admin:
        active_super_admins = await db.scalars(
            select(AdminUser)
            .where(
                AdminUser.role == "super_admin",
                AdminUser.is_active.is_(True),
            )
            .order_by(AdminUser.id)
            .with_for_update()
        )
        if len(list(active_super_admins)) <= 1:
            raise HTTPException(
                status_code=400,
                detail="You cannot demote or deactivate the last active Super Admin",
            )

    if "role" in data:
        data["role"] = data["role"].value

    for field, value in data.items():
        setattr(target, field, value)

    await db.commit()
    await db.refresh(target)
    return target
