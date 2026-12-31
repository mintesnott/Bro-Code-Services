import secrets
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
    OAuth2PasswordBearer,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.permissions import Permission, has_permission
from app.core.security import (
    decode_access_token,
    decode_miniapp_access_token,
    hash_device_key,
)
from app.db.session import get_db
from app.models import AdminUser, Customer, Device

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")

DbSession = Annotated[AsyncSession, Depends(get_db)]


async def get_current_admin(
    token: Annotated[str, Depends(oauth2_scheme)], db: DbSession
) -> AdminUser:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    decoded = decode_access_token(token)
    if decoded is None:
        raise unauthorized

    subject, token_version = decoded

    try:
        admin_id = uuid.UUID(subject)
    except ValueError:
        raise unauthorized

    admin = await db.get(AdminUser, admin_id)

    if (
        admin is None
        or not admin.is_active
        or admin.token_version != token_version
    ):
        raise unauthorized

    return admin


CurrentAdmin = Annotated[AdminUser, Depends(get_current_admin)]


def require_permission(permission: Permission):
    async def checker(admin: CurrentAdmin) -> AdminUser:
        if not has_permission(admin.role, permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission to do this")
        return admin

    return checker


async def require_bot(x_bot_key: Annotated[str | None, Header()] = None) -> None:
    if not x_bot_key or not secrets.compare_digest(
        x_bot_key.encode(), settings.BOT_API_KEY.encode()
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid bot key")


async def get_current_device(
    db: DbSession, x_device_key: Annotated[str | None, Header()] = None
) -> Device:
    if not x_device_key:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing device key")
    device = await db.scalar(
        select(Device).where(
            Device.key_hash == hash_device_key(x_device_key), Device.is_active.is_(True)
        )
    )
    if device is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid device key")
    device.last_seen_at = datetime.now(UTC)
    await db.commit()
    return device


CurrentDevice = Annotated[Device, Depends(get_current_device)]


miniapp_bearer = HTTPBearer(auto_error=False)


async def get_current_miniapp_customer(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(miniapp_bearer),
    ],
    db: DbSession,
) -> Customer:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired Mini App session",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized

    subject = decode_miniapp_access_token(credentials.credentials)
    if subject is None:
        raise unauthorized

    try:
        customer_id = uuid.UUID(subject)
    except ValueError:
        raise unauthorized

    customer = await db.get(Customer, customer_id)
    if customer is None or customer.is_blocked:
        raise unauthorized
    return customer


CurrentMiniAppCustomer = Annotated[
    Customer, Depends(get_current_miniapp_customer)
]
