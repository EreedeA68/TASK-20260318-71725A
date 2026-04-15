import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import OrmBase


class ImportBatchCreateRequest(BaseModel):
    entity_type: str = Field(..., min_length=1, max_length=100)
    source_name: str | None = Field(None, max_length=500)
    total_rows: int = Field(0, ge=0)
    lineage_metadata: dict | None = None


class ImportBatchResponse(OrmBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    entity_type: str
    source_name: str | None
    status: str
    total_rows: int
    success_count: int
    error_count: int
    imported_by: uuid.UUID | None
    started_at: datetime | None
    completed_at: datetime | None
    error_summary: dict | None
    lineage_metadata: dict | None
    created_at: datetime


class ImportRowRequest(BaseModel):
    rows: list[dict] = Field(..., min_length=1)


class ImportRowResultResponse(BaseModel):
    total: int = 0
    success: int = 0
    errors: int = 0
    details: list[dict] = []


class ImportBatchDetailResponse(OrmBase):
    id: uuid.UUID
    batch_id: uuid.UUID
    row_number: int
    status: str
    source_data: dict | None
    error_details: dict | None
    created_entity_id: uuid.UUID | None
    validation_error_id: uuid.UUID | None
    created_at: datetime
