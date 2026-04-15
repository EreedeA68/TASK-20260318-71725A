import uuid

from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.organization import validate_org_membership
from app.models.user import User
from app.services.rbac_service import check_permission


class PermissionRequired:
    """Reusable dependency that checks if the current user has a specific permission.

    Usage in a route:
        @router.get("/...", dependencies=[Depends(PermissionRequired("user", "read"))])
    Or inject for access to the validated org_id:
        org_id: uuid.UUID = Depends(PermissionRequired("user", "read"))
    """

    def __init__(self, resource: str, action: str):
        self.resource = resource
        self.action = action

    def __call__(
        self,
        current_user: User = Depends(get_current_user),
        organization_id: uuid.UUID = Depends(validate_org_membership),
        db: Session = Depends(get_db),
    ) -> uuid.UUID:
        has_perm = check_permission(
            db,
            user_id=current_user.id,
            organization_id=organization_id,
            resource=self.resource,
            action=self.action,
        )
        if not has_perm:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing permission: {self.resource}:{self.action}",
            )
        return organization_id
