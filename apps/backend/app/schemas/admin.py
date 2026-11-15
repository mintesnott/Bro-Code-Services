import uuid

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.core.permissions import AdminRole


class AdminCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=150)
    password: str = Field(min_length=10, max_length=128)
    role: AdminRole = AdminRole.ADMIN


class AdminUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=150)
    role: AdminRole | None = None
    is_active: bool | None = None


class PasswordReset(BaseModel):
    new_password: str = Field(min_length=10, max_length=128)


class AdminDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool