import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.organization import validate_org_membership
from app.dependencies.permissions import PermissionRequired
from app.models.user import User
from app.schemas.role import (
    PermissionResponse,
    RoleAssignRequest,
    RoleResponse,
    RoleRevokeRequest,
    UserRoleResponse,
)
from app.schemas.common import MessageResponse
from app.services.rbac_service import (
    assign_role,
    list_permissions,
    list_roles,
    list_user_roles,
    revoke_role,
)

router = APIRouter(prefix="/roles", tags=["Roles & Permissions"])


@router.get(
    "/",
    response_model=list[RoleResponse],
    dependencies=[Depends(PermissionRequired("role", "read"))],
)
def get_roles(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    return list_roles(db, organization_id)


@router.get(
    "/me",
    response_model=list[UserRoleResponse],
)
def get_my_roles(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list_user_roles(db, current_user.id, organization_id)


@router.post(
    "/assign",
    response_model=UserRoleResponse,
    dependencies=[Depends(PermissionRequired("role", "assign"))],
)
def assign(
    payload: RoleAssignRequest,
    request: Request,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    return assign_role(
        db,
        user_id=payload.user_id,
        role_name=payload.role_name,
        organization_id=organization_id,
        assigned_by=current_user.id,
        ip_address=ip,
    )


@router.post(
    "/revoke",
    response_model=MessageResponse,
    dependencies=[Depends(PermissionRequired("role", "revoke"))],
)
def revoke(
    payload: RoleRevokeRequest,
    request: Request,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    revoke_role(
        db,
        user_id=payload.user_id,
        role_name=payload.role_name,
        organization_id=organization_id,
        revoked_by=current_user.id,
        ip_address=ip,
    )
    return MessageResponse(message="Role revoked successfully")


@router.get(
    "/permissions",
    response_model=list[PermissionResponse],
    dependencies=[Depends(PermissionRequired("role", "read"))],
)
def get_permissions(
    _: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    return list_permissions(db)
