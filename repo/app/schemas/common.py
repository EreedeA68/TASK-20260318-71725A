import uuid
from datetime import datetime

from pydantic import BaseModel


class OrmBase(BaseModel):
    model_config = {"from_attributes": True}


class TimestampMixin(OrmBase):
    id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class MessageResponse(BaseModel):
    message: str
