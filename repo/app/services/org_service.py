import logging
import uuid

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

logger = logging.getLogger("org_service")

from app.core.constants import AuditAction, DEFAULT_ROLE_PERMISSIONS, RoleType
from app.models.organization import Organization
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.models.user_organization import UserOrganization
from app.models.user_role import UserRole
from app.services.audit_service import create_audit_log


def _seed_roles_and_permissions(
    db: Session, organization_id: uuid.UUID
) -> dict[str, Role]:
    """Create default roles and permissions for a new organization."""
    roles: dict[str, Role] = {}
    for role_type in RoleType:
        role = Role(
            name=role_type.value,
            description=f"Default {role_type.value} role",
            organization_id=organization_id,
        )
        db.add(role)
        db.flush()
        roles[role_type.value] = role

    # Assign permissions to roles
    for role_name, perm_keys in DEFAULT_ROLE_PERMISSIONS.items():
        role = roles[role_name.value if isinstance(role_name, RoleType) else role_name]
        for perm_key in perm_keys:
            resource, action = perm_key.split(":")
            permission = (
                db.query(Permission)
                .filter(Permission.resource == resource, Permission.action == action)
                .first()
            )
            if not permission:
                permission = Permission(resource=resource, action=action)
                db.add(permission)
                db.flush()
            rp = RolePermission(role_id=role.id, permission_id=permission.id)
            db.add(rp)

    return roles


def create_organization(
    db: Session,
    *,
    name: str,
    code: str,
    description: str | None,
    creator_id: uuid.UUID,
    ip_address: str | None = None,
) -> Organization:
    existing = db.query(Organization).filter(Organization.code == code).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Organization code already exists",
        )

    org = Organization(name=name, code=code, description=description)
    db.add(org)
    db.flush()

    # Link creator to org
    membership = UserOrganization(user_id=creator_id, organization_id=org.id)
    db.add(membership)
    db.flush()

    # Seed roles + permissions
    roles = _seed_roles_and_permissions(db, org.id)

    # Assign admin role to creator
    admin_role = roles[RoleType.ADMIN.value]
    user_role = UserRole(
        user_id=creator_id, role_id=admin_role.id, organization_id=org.id
    )
    db.add(user_role)

    db.commit()
    db.refresh(org)

    create_audit_log(
        db,
        action=AuditAction.ORG_CREATE,
        user_id=creator_id,
        organization_id=org.id,
        resource_type="organization",
        resource_id=str(org.id),
        ip_address=ip_address,
    )
    return org


def join_organization(
    db: Session,
    *,
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
    ip_address: str | None = None,
) -> UserOrganization:
    org = db.query(Organization).filter(Organization.id == organization_id).first()
    if not org:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found",
        )

    existing = (
        db.query(UserOrganization)
        .filter(
            UserOrganization.user_id == user_id,
            UserOrganization.organization_id == organization_id,
        )
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User already belongs to this organization",
        )

    membership = UserOrganization(user_id=user_id, organization_id=organization_id)
    db.add(membership)

    # Assign default 'user' role
    user_role_obj = (
        db.query(Role)
        .filter(
            Role.name == RoleType.USER.value,
            Role.organization_id == organization_id,
        )
        .first()
    )
    if user_role_obj:
        ur = UserRole(
            user_id=user_id,
            role_id=user_role_obj.id,
            organization_id=organization_id,
        )
        db.add(ur)

    db.commit()
    db.refresh(membership)

    create_audit_log(
        db,
        action=AuditAction.ORG_JOIN,
        user_id=user_id,
        organization_id=organization_id,
        resource_type="organization",
        resource_id=str(organization_id),
        ip_address=ip_address,
    )
    return membership


def get_organization_by_id(
    db: Session, organization_id: uuid.UUID
) -> Organization | None:
    return db.query(Organization).filter(Organization.id == organization_id).first()


def list_user_organizations(
    db: Session, user_id: uuid.UUID
) -> list[Organization]:
    memberships = (
        db.query(UserOrganization)
        .filter(UserOrganization.user_id == user_id)
        .all()
    )
    org_ids = [m.organization_id for m in memberships]
    if not org_ids:
        return []
    return db.query(Organization).filter(Organization.id.in_(org_ids)).all()
