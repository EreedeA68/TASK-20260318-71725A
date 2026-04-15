import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import OrmBase


class ValidationRuleCreateRequest(BaseModel):
    entity_type: str = Field(..., min_length=1, max_length=100)
    rule_type: str = Field(..., pattern=r"^(missing|duplicate|range|custom)$")
    rule_config: dict
    description: str | None = Field(None, max_length=500)


class ValidationRuleResponse(OrmBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    entity_type: str
    rule_type: str
    rule_config: dict
    is_active: bool
    description: str | None
    created_at: datetime


class ValidationRunRequest(BaseModel):
    entity_type: str = Field(..., min_length=1, max_length=100)


class ValidationErrorLogResponse(OrmBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    entity_type: str
    record_id: str
    rule_id: uuid.UUID | None
    error_type: str
    error_details: dict | None
    is_resolved: bool
    created_at: datetime


class ValidationErrorResolveRequest(BaseModel):
    error_ids: list[uuid.UUID] = Field(..., min_length=1)


class ValidationErrorQuery(BaseModel):
    entity_type: str | None = None
    error_type: str | None = None
    is_resolved: bool | None = None
    offset: int = Field(0, ge=0)
    limit: int = Field(50, ge=1, le=200)
