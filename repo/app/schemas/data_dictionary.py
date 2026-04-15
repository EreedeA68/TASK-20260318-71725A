import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import OrmBase


class DataDictionaryCreateRequest(BaseModel):
    entity_type: str = Field(..., min_length=1, max_length=100)
    field_name: str = Field(..., min_length=1, max_length=255)
    data_type: str = Field(
        ..., pattern=r"^(string|integer|float|date|datetime|boolean|uuid|json)$"
    )
    display_name: str | None = Field(None, max_length=255)
    description: str | None = Field(None, max_length=1000)
    is_required: bool = False
    is_sensitive: bool = False
    validation_rules: dict | None = None
    allowed_values: list | None = None
    default_value: str | None = Field(None, max_length=500)
    owner: str | None = Field(None, max_length=255)


class DataDictionaryUpdateRequest(BaseModel):
    display_name: str | None = None
    description: str | None = None
    data_type: str | None = None
    is_required: bool | None = None
    is_sensitive: bool | None = None
    validation_rules: dict | None = None
    allowed_values: list | None = None
    default_value: str | None = None
    owner: str | None = None
    is_active: bool | None = None


class DataDictionaryResponse(OrmBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    entity_type: str
    field_name: str
    display_name: str | None
    description: str | None
    data_type: str
    is_required: bool
    is_sensitive: bool
    validation_rules: dict | None
    allowed_values: list | None
    default_value: str | None
    owner: str | None
    is_active: bool
    created_at: datetime
