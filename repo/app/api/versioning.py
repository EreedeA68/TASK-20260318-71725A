import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.organization import validate_org_membership
from app.dependencies.permissions import PermissionRequired
from app.models.user import User
from app.schemas.versioning import DataVersionResponse, RollbackRequest
from app.services.versioning_service import (
    create_version_snapshot,
    get_version,
    list_versions,
    rollback_entity,
)

router = APIRouter(prefix="/versions", tags=["Versioning & Rollback"])


@router.get(
    "/",
    response_model=list[DataVersionResponse],
    dependencies=[Depends(PermissionRequired("version", "read"))],
)
def get_versions(
    entity_type: str = Query(...),
    entity_id: uuid.UUID = Query(...),
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    return list_versions(db, organization_id, entity_type, entity_id)


@router.get(
    "/{version_id}",
    response_model=DataVersionResponse,
    dependencies=[Depends(PermissionRequired("version", "read"))],
)
def get_single_version(
    version_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    return get_version(db, organization_id, version_id)


@router.post(
    "/snapshot",
    response_model=DataVersionResponse,
    status_code=201,
    dependencies=[Depends(PermissionRequired("version", "create"))],
)
def create_snapshot(
    entity_type: str = Query(...),
    entity_id: uuid.UUID = Query(...),
    request: Request = None,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    return create_version_snapshot(
        db,
        organization_id=organization_id,
        entity_type=entity_type,
        entity_id=entity_id,
        created_by=current_user.id,
        ip_address=ip,
    )


@router.post(
    "/rollback",
    response_model=DataVersionResponse,
    dependencies=[Depends(PermissionRequired("version", "rollback"))],
)
def rollback(
    entity_type: str = Query(...),
    entity_id: uuid.UUID = Query(...),
    payload: RollbackRequest = ...,
    request: Request = None,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    return rollback_entity(
        db,
        organization_id=organization_id,
        entity_type=entity_type,
        entity_id=entity_id,
        version_number=payload.version_number,
        user_id=current_user.id,
        ip_address=ip,
    )
