import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.organization import validate_org_membership
from app.dependencies.permissions import PermissionRequired
from app.models.user import User
from app.schemas.export import (
    ExportFieldPolicyCreateRequest,
    ExportFieldPolicyResponse,
    ExportJobCreateRequest,
    ExportJobDetailResponse,
    ExportJobResponse,
)
from app.services.export_service import (
    create_export_job,
    create_field_policy,
    get_export_job,
    list_export_jobs,
    list_field_policies,
    process_export_job,
)

router = APIRouter(prefix="/exports", tags=["Export Governance"])


def _resolve_user_role(db: Session, user_id: uuid.UUID, organization_id: uuid.UUID) -> str:
    """Determine the most-restrictive role for export masking.

    When a user holds multiple roles, masking must use the role with the
    strictest desensitization.  Restrictiveness order (most first):
    auditor > user > reviewer > admin.
    """
    from app.models.user_role import UserRole
    from app.models.role import Role

    user_roles = (
        db.query(Role.name)
        .join(UserRole, UserRole.role_id == Role.id)
        .filter(
            UserRole.user_id == user_id,
            UserRole.organization_id == organization_id,
        )
        .all()
    )
    role_names = {r[0] for r in user_roles}
    for rp in ["auditor", "user", "reviewer", "admin"]:
        if rp in role_names:
            return rp
    return "user"


@router.post(
    "/",
    response_model=ExportJobResponse,
    status_code=201,
    dependencies=[Depends(PermissionRequired("export", "create"))],
)
def request_export(
    payload: ExportJobCreateRequest,
    request: Request,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    role = _resolve_user_role(db, current_user.id, organization_id)
    return create_export_job(
        db,
        organization_id=organization_id,
        requested_by=current_user.id,
        entity_type=payload.entity_type,
        filters=payload.filters,
        requester_role=role,
        ip_address=ip,
    )


@router.get(
    "/",
    response_model=list[ExportJobResponse],
    dependencies=[Depends(PermissionRequired("export", "read"))],
)
def list_exports(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return list_export_jobs(db, organization_id, offset=offset, limit=limit)


# ── Field Policies (must be before /{job_id} to avoid path param collision) ──

@router.post(
    "/policies",
    response_model=ExportFieldPolicyResponse,
    status_code=201,
    dependencies=[Depends(PermissionRequired("export", "create"))],
)
def create_policy(
    payload: ExportFieldPolicyCreateRequest,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    return create_field_policy(
        db,
        organization_id=organization_id,
        entity_type=payload.entity_type,
        role_name=payload.role_name,
        allowed_fields=payload.allowed_fields,
    )


@router.get(
    "/policies",
    response_model=list[ExportFieldPolicyResponse],
    dependencies=[Depends(PermissionRequired("export", "read"))],
)
def list_policies(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    return list_field_policies(db, organization_id)


# ── Individual Job ──

@router.get(
    "/{job_id}",
    response_model=ExportJobDetailResponse,
    dependencies=[Depends(PermissionRequired("export", "read"))],
)
def get_export(
    job_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    return get_export_job(db, job_id, organization_id)


@router.post(
    "/{job_id}/process",
    response_model=ExportJobResponse,
    dependencies=[Depends(PermissionRequired("export", "create"))],
)
def process_export(
    job_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Manually trigger processing of a pending export job."""
    role_name = _resolve_user_role(db, current_user.id, organization_id)
    return process_export_job(db, job_id, role_name=role_name, organization_id=organization_id)
