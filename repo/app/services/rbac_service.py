import logging
import uuid

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

logger = logging.getLogger("rbac_service")

from app.core.constants import AuditAction
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.models.user_organization import UserOrganization
from app.models.user_role import UserRole
from app.services.audit_service import create_audit_log


def get_user_permissions(
    db: Session, user_id: uuid.UUID, organization_id: uuid.UUID
) -> set[str]:
    """Return the set of 'resource:action' strings for a user in an organization."""
    user_roles = (
        db.query(UserRole)
        .filter(
            UserRole.user_id == user_id,
            UserRole.organization_id == organization_id,
        )
        .all()
    )
    if not user_roles:
        return set()

    role_ids = [ur.role_id for ur in user_roles]
    role_perms = (
        db.query(RolePermission)
        .filter(RolePermission.role_id.in_(role_ids))
        .all()
    )
    perm_ids = [rp.permission_id for rp in role_perms]
    if not perm_ids:
        return set()

    permissions = db.query(Permission).filter(Permission.id.in_(perm_ids)).all()
    return {f"{p.resource}:{p.action}" for p in permissions}


def check_permission(
    db: Session,
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
    resource: str,
    action: str,
) -> bool:
    perms = get_user_permissions(db, user_id, organization_id)
    return f"{resource}:{action}" in perms


def assign_role(
    db: Session,
    *,
    user_id: uuid.UUID,
    role_name: str,
    organization_id: uuid.UUID,
    assigned_by: uuid.UUID,
    ip_address: str | None = None,
) -> UserRole:
    # Verify user belongs to the org
    membership = (
        db.query(UserOrganization)
        .filter(
            UserOrganization.user_id == user_id,
            UserOrganization.organization_id == organization_id,
        )
        .first()
    )
    if not membership:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User does not belong to this organization",
        )

    role = (
        db.query(Role)
        .filter(Role.name == role_name, Role.organization_id == organization_id)
        .first()
    )
    if not role:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Role '{role_name}' not found in this organization",
        )

    existing = (
        db.query(UserRole)
        .filter(
            UserRole.user_id == user_id,
            UserRole.role_id == role.id,
            UserRole.organization_id == organization_id,
        )
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User already has this role",
        )

    user_role = UserRole(
        user_id=user_id, role_id=role.id, organization_id=organization_id
    )
    db.add(user_role)
    db.commit()
    db.refresh(user_role)

    create_audit_log(
        db,
        action=AuditAction.ROLE_ASSIGN,
        user_id=assigned_by,
        organization_id=organization_id,
        resource_type="user_role",
        resource_id=str(user_role.id),
        metadata_json={"target_user_id": str(user_id), "role": role_name},
        ip_address=ip_address,
    )
    return user_role


def revoke_role(
    db: Session,
    *,
    user_id: uuid.UUID,
    role_name: str,
    organization_id: uuid.UUID,
    revoked_by: uuid.UUID,
    ip_address: str | None = None,
) -> None:
    role = (
        db.query(Role)
        .filter(Role.name == role_name, Role.organization_id == organization_id)
        .first()
    )
    if not role:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Role '{role_name}' not found in this organization",
        )

    user_role = (
        db.query(UserRole)
        .filter(
            UserRole.user_id == user_id,
            UserRole.role_id == role.id,
            UserRole.organization_id == organization_id,
        )
        .first()
    )
    if not user_role:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User does not have this role",
        )

    db.delete(user_role)
    db.commit()

    create_audit_log(
        db,
        action=AuditAction.ROLE_REVOKE,
        user_id=revoked_by,
        organization_id=organization_id,
        resource_type="user_role",
        metadata_json={"target_user_id": str(user_id), "role": role_name},
        ip_address=ip_address,
    )


def list_roles(
    db: Session, organization_id: uuid.UUID
) -> list[Role]:
    return (
        db.query(Role).filter(Role.organization_id == organization_id).all()
    )


def list_user_roles(
    db: Session, user_id: uuid.UUID, organization_id: uuid.UUID
) -> list[UserRole]:
    return (
        db.query(UserRole)
        .filter(
            UserRole.user_id == user_id,
            UserRole.organization_id == organization_id,
        )
        .all()
    )


def list_permissions(db: Session) -> list[Permission]:
    return db.query(Permission).all()
