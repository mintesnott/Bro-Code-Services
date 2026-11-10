from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select

from app.api.deps import CurrentAdmin, DbSession
from app.core.security import create_access_token, verify_password
from app.models import AdminUser
from app.schemas.auth import AdminOut, Token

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
    return Token(access_token=create_access_token(str(admin.id)))


@router.get("/me", response_model=AdminOut)
async def me(admin: CurrentAdmin):
    return admin