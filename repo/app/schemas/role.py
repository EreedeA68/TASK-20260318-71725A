import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import OrmBase


class RoleResponse(OrmBase):
    id: uuid.UUID
    name: str
    description: str | None
    organization_id: uuid.UUID
    created_at: datetime


class PermissionResponse(OrmBase):
    id: uuid.UUID
    resource: str
    action: str
    description: str | None


class RoleAssignRequest(BaseModel):
    user_id: uuid.UUID
    role_name: str = Field(..., min_length=1)


class RoleRevokeRequest(BaseModel):
    user_id: uuid.UUID
    role_name: str = Field(..., min_length=1)


class UserRoleResponse(OrmBase):
    id: uuid.UUID
    user_id: uuid.UUID
    role_id: uuid.UUID
    organization_id: uuid.UUID
    created_at: datetime
