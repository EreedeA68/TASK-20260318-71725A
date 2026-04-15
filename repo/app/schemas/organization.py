import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import OrmBase


class OrganizationCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    code: str = Field(..., min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")
    description: str | None = None


class OrganizationResponse(OrmBase):
    id: uuid.UUID
    name: str
    code: str
    description: str | None
    created_at: datetime
    updated_at: datetime


class OrganizationJoinRequest(BaseModel):
    organization_id: uuid.UUID


class UserOrganizationResponse(OrmBase):
    id: uuid.UUID
    user_id: uuid.UUID
    organization_id: uuid.UUID
    created_at: datetime
