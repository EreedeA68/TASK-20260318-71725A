import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import OrmBase


class ExportJobCreateRequest(BaseModel):
    entity_type: str = Field(
        ..., pattern=r"^(user|organization|approval_instance|workflow|metric)$"
    )
    filters: dict | None = None


class ExportJobResponse(OrmBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    requested_by: uuid.UUID
    entity_type: str
    filters: dict | None
    status: str
    row_count: int | None
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None


class ExportJobDetailResponse(ExportJobResponse):
    result_data: dict | None


class ExportFieldPolicyCreateRequest(BaseModel):
    entity_type: str = Field(..., min_length=1, max_length=100)
    role_name: str = Field(..., min_length=1, max_length=50)
    allowed_fields: list[str] = Field(..., min_length=1)


class ExportFieldPolicyResponse(OrmBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    entity_type: str
    role_name: str
    allowed_fields: list[str]
    created_at: datetime
