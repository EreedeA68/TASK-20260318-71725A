import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.organization import validate_org_membership
from app.dependencies.permissions import PermissionRequired
from app.models.user import User
from app.schemas.governance import (
    AttachmentMetadataResponse,
    FileAccessLogResponse,
    FileUploadValidationRequest,
    FileUploadValidationResponse,
)
from app.services.file_governance_service import (
    get_attachment,
    list_attachments,
    list_file_access_logs,
    log_file_access,
    upload_file,
    validate_file_upload,
)

router = APIRouter(prefix="/governance", tags=["File Governance"])


@router.post(
    "/files/validate",
    response_model=FileUploadValidationResponse,
    dependencies=[Depends(PermissionRequired("attachment", "create"))],
)
def validate_upload(
    payload: FileUploadValidationRequest,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    result = validate_file_upload(
        db,
        organization_id=organization_id,
        file_name=payload.file_name,
        file_size=payload.file_size,
        file_type=payload.file_type,
        file_hash=payload.file_hash,
    )
    return result


@router.post(
    "/files/{attachment_id}/access",
    response_model=FileAccessLogResponse,
    dependencies=[Depends(PermissionRequired("attachment", "read"))],
)
def record_file_access(
    attachment_id: uuid.UUID,
    access_type: str = Query("download"),
    request: Request = None,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    return log_file_access(
        db,
        attachment_id=attachment_id,
        user_id=current_user.id,
        organization_id=organization_id,
        access_type=access_type,
        ip_address=ip,
    )


@router.get(
    "/files/access-logs",
    response_model=list[FileAccessLogResponse],
    dependencies=[Depends(PermissionRequired("audit", "read"))],
)
def get_file_access_logs(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    attachment_id: Optional[uuid.UUID] = Query(None),
    user_id: Optional[uuid.UUID] = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return list_file_access_logs(
        db,
        organization_id,
        attachment_id=attachment_id,
        user_id=user_id,
        offset=offset,
        limit=limit,
    )


@router.post(
    "/files/upload",
    response_model=AttachmentMetadataResponse,
    status_code=201,
    dependencies=[Depends(PermissionRequired("attachment", "create"))],
)
def upload_attachment(
    file: UploadFile = File(...),
    request: Request = None,
    business_record_type: Optional[str] = Query(None),
    business_record_id: Optional[uuid.UUID] = Query(None),
    approval_instance_id: Optional[uuid.UUID] = Query(None),
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Upload a file with metadata persistence and ownership linkage."""
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    return upload_file(
        db,
        organization_id=organization_id,
        uploaded_by=current_user.id,
        file=file,
        business_record_type=business_record_type,
        business_record_id=business_record_id,
        approval_instance_id=approval_instance_id,
        ip_address=ip,
    )


@router.get(
    "/files",
    response_model=list[AttachmentMetadataResponse],
    dependencies=[Depends(PermissionRequired("attachment", "read"))],
)
def list_files(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return list_attachments(
        db, organization_id, user_id=current_user.id, offset=offset, limit=limit
    )


@router.get(
    "/files/{attachment_id}",
    response_model=AttachmentMetadataResponse,
    dependencies=[Depends(PermissionRequired("attachment", "read"))],
)
def get_file(
    attachment_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_attachment(db, attachment_id, organization_id, user_id=current_user.id)
