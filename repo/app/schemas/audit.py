import uuid
from datetime import datetime

from pydantic import BaseModel

from app.schemas.common import OrmBase


class AuditLogResponse(OrmBase):
    id: uuid.UUID
    user_id: uuid.UUID | None
    organization_id: uuid.UUID | None
    action: str
    resource_type: str | None
    resource_id: str | None
    metadata_json: dict | None
    ip_address: str | None
    timestamp: datetime


class AuditLogQuery(BaseModel):
    action: str | None = None
    user_id: uuid.UUID | None = None
    offset: int = 0
    limit: int = 50
