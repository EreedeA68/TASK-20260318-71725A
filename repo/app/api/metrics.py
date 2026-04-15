import uuid
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.organization import validate_org_membership
from app.dependencies.permissions import PermissionRequired
from app.schemas.metrics import MetricSnapshotResponse, MetricsSummaryResponse
from app.services.metrics_service import (
    generate_daily_snapshot,
    get_latest_summary,
    get_metric_snapshots,
)

router = APIRouter(prefix="/metrics", tags=["Metrics & Analytics"])


@router.get(
    "/",
    response_model=list[MetricSnapshotResponse],
    dependencies=[Depends(PermissionRequired("metrics", "read"))],
)
def list_metrics(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    metric_name: Optional[str] = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return get_metric_snapshots(
        db,
        organization_id,
        date_from=date_from,
        date_to=date_to,
        metric_name=metric_name,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/summary",
    response_model=list[MetricsSummaryResponse],
    dependencies=[Depends(PermissionRequired("metrics", "read"))],
)
def metrics_summary(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    return get_latest_summary(db, organization_id)


@router.post(
    "/snapshot",
    response_model=list[MetricSnapshotResponse],
    status_code=201,
    dependencies=[Depends(PermissionRequired("metrics", "create"))],
)
def trigger_snapshot(
    target_date: date = Query(...),
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    """Manually trigger metric snapshot generation for a specific date."""
    return generate_daily_snapshot(db, organization_id, target_date)
