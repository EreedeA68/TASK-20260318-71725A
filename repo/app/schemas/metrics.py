import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field

from app.schemas.common import OrmBase


class MetricSnapshotResponse(OrmBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    metric_date: date
    metric_name: str
    metric_value: float
    metric_metadata: dict | None
    created_at: datetime


class MetricsQuery(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    metric_name: str | None = None
    offset: int = Field(0, ge=0)
    limit: int = Field(100, ge=1, le=500)


class MetricsSummaryResponse(BaseModel):
    metric_name: str
    latest_value: float
    metric_date: date
    metric_metadata: dict | None = None
