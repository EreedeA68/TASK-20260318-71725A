import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.organization import validate_org_membership
from app.dependencies.permissions import PermissionRequired
from app.models.user import User
from app.schemas.import_batch import (
    ImportBatchCreateRequest,
    ImportBatchDetailResponse,
    ImportBatchResponse,
    ImportRowRequest,
    ImportRowResultResponse,
)
from app.services.import_batch_service import (
    complete_import_batch,
    get_batch_details,
    get_import_batch,
    list_import_batches,
    create_import_batch,
    process_import_rows,
)

router = APIRouter(prefix="/import-batches", tags=["Import Governance"])


@router.post(
    "/",
    response_model=ImportBatchResponse,
    status_code=201,
    dependencies=[Depends(PermissionRequired("validation", "create"))],
)
def create_batch(
    payload: ImportBatchCreateRequest,
    request: Request,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    return create_import_batch(
        db,
        organization_id=organization_id,
        entity_type=payload.entity_type,
        source_name=payload.source_name,
        imported_by=current_user.id,
        total_rows=payload.total_rows,
        lineage_metadata=payload.lineage_metadata,
        ip_address=ip,
    )


@router.get(
    "/",
    response_model=list[ImportBatchResponse],
    dependencies=[Depends(PermissionRequired("validation", "read"))],
)
def list_batches(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    entity_type: Optional[str] = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return list_import_batches(
        db, organization_id, entity_type=entity_type, offset=offset, limit=limit,
    )


@router.get(
    "/{batch_id}",
    response_model=ImportBatchResponse,
    dependencies=[Depends(PermissionRequired("validation", "read"))],
)
def get_batch(
    batch_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    return get_import_batch(db, batch_id, organization_id)


@router.get(
    "/{batch_id}/details",
    response_model=list[ImportBatchDetailResponse],
    dependencies=[Depends(PermissionRequired("validation", "read"))],
)
def get_batch_detail_rows(
    batch_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    status_filter: Optional[str] = Query(None, alias="status"),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return get_batch_details(
        db, batch_id, organization_id,
        status_filter=status_filter, offset=offset, limit=limit,
    )


@router.post(
    "/{batch_id}/rows",
    response_model=ImportRowResultResponse,
    dependencies=[Depends(PermissionRequired("validation", "create"))],
)
def ingest_rows(
    batch_id: uuid.UUID,
    payload: ImportRowRequest,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    """Ingest and validate rows into an import batch.

    Each row is validated against the batch's entity type. Valid rows are
    recorded as successes; invalid rows are recorded as errors with linked
    validation error log entries.
    """
    return process_import_rows(
        db,
        batch_id=batch_id,
        organization_id=organization_id,
        rows=payload.rows,
    )


@router.post(
    "/{batch_id}/complete",
    response_model=ImportBatchResponse,
    dependencies=[Depends(PermissionRequired("validation", "create"))],
)
def complete_batch(
    batch_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    return complete_import_batch(db, batch_id, organization_id)
