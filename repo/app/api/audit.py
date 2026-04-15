import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.organization import validate_org_membership
from app.dependencies.permissions import PermissionRequired
from app.schemas.audit import AuditLogResponse
from app.services.audit_service import list_audit_logs

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs"])


@router.get(
    "/",
    response_model=list[AuditLogResponse],
    dependencies=[Depends(PermissionRequired("audit", "read"))],
)
def get_audit_logs(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    action: Optional[str] = Query(None),
    user_id: Optional[uuid.UUID] = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return list_audit_logs(
        db,
        organization_id=organization_id,
        action=action,
        user_id=user_id,
        offset=offset,
        limit=limit,
    )
