import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import OrmBase


class DataVersionResponse(OrmBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    entity_type: str
    entity_id: uuid.UUID
    version_number: int
    snapshot_data: dict
    created_by: uuid.UUID | None
    created_at: datetime


class RollbackRequest(BaseModel):
    version_number: int = Field(..., ge=1)


class DataVersionQuery(BaseModel):
    entity_type: str
    entity_id: uuid.UUID
