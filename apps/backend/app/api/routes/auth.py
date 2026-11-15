import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy import delete, select

from app.api.deps import CurrentAdmin, DbSession, require_permission
from app.core.permissions import Permission
from app.core.security import create_access_token, hash_password, verify_password
from app.models import AdminUser
from app.models.telegram_link_token import TelegramLinkToken
from app.schemas.auth import AdminOut, PasswordChange, Token

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=Token)
async def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DbSession):
    admin = await db.scalar(
        select(AdminUser).where(AdminUser.email == form.username.strip().lower())
    )
    if admin is None or not admin.is_active or not verify_password(form.password, admin.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return Token(
    access_token=create_access_token(
        str(admin.id),
        admin.token_version,
    )
)


class TelegramLinkCodeOut(BaseModel):
    code: str
    expires_in_seconds: int = 600


@router.post(
    "/telegram-link-code",
    response_model=TelegramLinkCodeOut,
    dependencies=[Depends(require_permission(Permission.ORDERS_VIEW))],
)
async def create_telegram_link_code(admin: CurrentAdmin, db: DbSession):
    # Lock the account before changing its active linking token.
    locked_admin = await db.scalar(
        select(AdminUser)
        .where(AdminUser.id == admin.id)
        .with_for_update()
    )
    if locked_admin is None or not locked_admin.is_active:
        raise HTTPException(status_code=401, detail="Authentication required")

    # Only the newest unused code for this account remains valid.
    await db.execute(
        delete(TelegramLinkToken).where(
            TelegramLinkToken.admin_id == locked_admin.id,
            TelegramLinkToken.used_at.is_(None),
        )
    )

    code = secrets.token_hex(8).upper()
    db.add(
        TelegramLinkToken(
            admin_id=admin.id,
            token_hash=hashlib.sha256(code.encode()).hexdigest(),
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )
    )
    await db.commit()
    return TelegramLinkCodeOut(code=code)


@router.get("/me", response_model=AdminOut)
async def me(admin: CurrentAdmin):
    return admin


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    payload: PasswordChange,
    admin: CurrentAdmin,
    db: DbSession,
):
    if not verify_password(payload.current_password, admin.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )

    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from the current password",
        )

    admin.password_hash = hash_password(payload.new_password)
    admin.token_version += 1

    await db.commit()

    return Response(status_code=status.HTTP_204_NO_CONTENT)