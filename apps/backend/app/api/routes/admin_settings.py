import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from app.api.deps import DbSession, require_permission
from app.core.permissions import Permission
from app.core.security import generate_device_key, hash_device_key
from app.models import Device, ReceivingAccount
from app.schemas.payment import (
    DeviceCreate,
    DeviceCreated,
    DeviceOut,
    DeviceUpdate,
    ReceivingAccountCreate,
    ReceivingAccountOut,
    ReceivingAccountUpdate,
)

router = APIRouter(
    prefix="/admin",
    tags=["admin: settings"],
    dependencies=[Depends(require_permission(Permission.SETTINGS_MANAGE))],
)


async def _ensure_account(db, account_id: uuid.UUID | None) -> None:
    if account_id and not await db.get(ReceivingAccount, account_id):
        raise HTTPException(404, "Receiving account not found")


@router.post("/receiving-accounts", response_model=ReceivingAccountOut, status_code=201)
async def create_account(payload: ReceivingAccountCreate, db: DbSession):
    account = ReceivingAccount(**payload.model_dump())
    db.add(account)
    await db.commit()
    await db.refresh(account)
    return account


@router.get("/receiving-accounts", response_model=list[ReceivingAccountOut])
async def list_accounts(db: DbSession):
    return (await db.scalars(select(ReceivingAccount).order_by(ReceivingAccount.created_at))).all()


@router.patch("/receiving-accounts/{account_id}", response_model=ReceivingAccountOut)
async def update_account(account_id: uuid.UUID, payload: ReceivingAccountUpdate, db: DbSession):
    account = await db.get(ReceivingAccount, account_id)
    if not account:
        raise HTTPException(404, "Receiving account not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(account, field, value)
    await db.commit()
    await db.refresh(account)
    return account


@router.post("/devices", response_model=DeviceCreated, status_code=201)
async def create_device(payload: DeviceCreate, db: DbSession):
    await _ensure_account(db, payload.receiving_account_id)
    key = generate_device_key()
    device = Device(
        name=payload.name, receiving_account_id=payload.receiving_account_id,
        key_hash=hash_device_key(key),
    )
    db.add(device)
    await db.commit()
    await db.refresh(device)
    return DeviceCreated(**DeviceOut.model_validate(device).model_dump(), api_key=key)


@router.get("/devices", response_model=list[DeviceOut])
async def list_devices(db: DbSession):
    return (await db.scalars(select(Device).order_by(Device.created_at))).all()


@router.patch("/devices/{device_id}", response_model=DeviceOut)
async def update_device(device_id: uuid.UUID, payload: DeviceUpdate, db: DbSession):
    device = await db.get(Device, device_id)
    if not device:
        raise HTTPException(404, "Device not found")
    data = payload.model_dump(exclude_unset=True)
    await _ensure_account(db, data.get("receiving_account_id"))
    for field, value in data.items():
        setattr(device, field, value)
    await db.commit()
    await db.refresh(device)
    return device


@router.post("/devices/{device_id}/rotate-key", response_model=DeviceCreated)
async def rotate_device_key(device_id: uuid.UUID, db: DbSession):
    device = await db.get(Device, device_id)
    if not device:
        raise HTTPException(404, "Device not found")
    key = generate_device_key()
    device.key_hash = hash_device_key(key)  # the old key stops working immediately
    await db.commit()
    await db.refresh(device)
    return DeviceCreated(**DeviceOut.model_validate(device).model_dump(), api_key=key)