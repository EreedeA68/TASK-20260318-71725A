import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import OrmBase


class FileAccessLogResponse(OrmBase):
    id: uuid.UUID
    attachment_id: uuid.UUID
    user_id: uuid.UUID
    organization_id: uuid.UUID
    access_type: str
    ip_address: str | None
    timestamp: datetime


class FileUploadValidationRequest(BaseModel):
    file_name: str = Field(..., min_length=1, max_length=500)
    file_size: int = Field(..., gt=0)
    file_type: str = Field(..., min_length=1, max_length=255)
    file_hash: str = Field(..., min_length=1, max_length=128)


class FileUploadValidationResponse(BaseModel):
    valid: bool
    errors: list[str] = []
    duplicate_of: uuid.UUID | None = None


class AttachmentMetadataResponse(OrmBase):
    id: uuid.UUID
    file_name: str
    file_size: int
    file_type: str
    file_hash: str | None
    organization_id: uuid.UUID
    uploaded_by: uuid.UUID | None
    approval_instance_id: uuid.UUID | None
    business_record_type: str | None
    business_record_id: uuid.UUID | None
    created_at: datetime
