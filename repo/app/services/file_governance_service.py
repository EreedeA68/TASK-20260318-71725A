"""File governance: upload, access logging, validation, and deduplication.

Rules:
  - Max file size: 20 MB (configurable)
  - SHA-256 fingerprint deduplication
  - MIME type / file format validation
  - All access events are logged
  - Ownership enforced via org_id + user role + business record linkage
"""

import hashlib
import logging
import os
import uuid

logger = logging.getLogger("file_governance_service")
from datetime import datetime, timezone

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import AuditAction
from app.models.attachment_metadata import AttachmentMetadata
from app.models.file_access_log import FileAccessLog
from app.services.audit_service import create_audit_log

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "uploads")

# Allowed MIME types for uploads
ALLOWED_MIME_TYPES: set[str] = {
    # Documents
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-excel",
    "text/plain",
    "text/csv",
    # Images
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/webp",
    "image/bmp",
    "image/tiff",
    # Archives
    "application/zip",
    "application/x-zip-compressed",
    # Medical-specific
    "application/dicom",
    "application/hl7-v2",
}

# Map file extensions to expected MIME types for cross-validation
_EXTENSION_MIME_MAP: dict[str, set[str]] = {
    ".pdf": {"application/pdf"},
    ".doc": {"application/msword"},
    ".docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
    ".xls": {"application/vnd.ms-excel"},
    ".xlsx": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
    ".csv": {"text/csv", "text/plain"},
    ".txt": {"text/plain"},
    ".jpg": {"image/jpeg"},
    ".jpeg": {"image/jpeg"},
    ".png": {"image/png"},
    ".gif": {"image/gif"},
    ".webp": {"image/webp"},
    ".bmp": {"image/bmp"},
    ".tiff": {"image/tiff"},
    ".tif": {"image/tiff"},
    ".zip": {"application/zip", "application/x-zip-compressed"},
}


def validate_file_upload(
    db: Session,
    *,
    organization_id: uuid.UUID,
    file_name: str,
    file_size: int,
    file_type: str,
    file_hash: str,
) -> dict:
    """Validate an upload before it proceeds. Returns validation result."""
    errors: list[str] = []
    duplicate_of: uuid.UUID | None = None

    # Size check
    if file_size > settings.MAX_UPLOAD_SIZE_BYTES:
        max_mb = settings.MAX_UPLOAD_SIZE_BYTES / (1024 * 1024)
        errors.append(f"File size exceeds maximum allowed ({max_mb:.0f} MB)")

    # Empty file
    if file_size <= 0:
        errors.append("File size must be greater than zero")

    # File name sanity
    if not file_name or len(file_name) > 500:
        errors.append("Invalid file name")

    # MIME type validation
    if file_type and file_type.lower() not in ALLOWED_MIME_TYPES:
        errors.append(
            f"File type '{file_type}' is not allowed. "
            f"Accepted types include PDF, Office documents, images, and CSV."
        )

    # Extension-to-MIME cross-validation
    if file_name and file_type:
        ext = ""
        dot_idx = file_name.rfind(".")
        if dot_idx >= 0:
            ext = file_name[dot_idx:].lower()
        if ext in _EXTENSION_MIME_MAP:
            expected_mimes = _EXTENSION_MIME_MAP[ext]
            if file_type.lower() not in expected_mimes:
                errors.append(
                    f"File extension '{ext}' does not match declared type '{file_type}'"
                )

    # Deduplication: check if same hash already exists in this org
    if file_hash:
        existing = (
            db.query(AttachmentMetadata)
            .filter(
                AttachmentMetadata.organization_id == organization_id,
                AttachmentMetadata.file_hash == file_hash,
            )
            .first()
        )
        if existing:
            duplicate_of = existing.id

    valid = len(errors) == 0
    action = AuditAction.FILE_UPLOAD_VALIDATED if valid else AuditAction.FILE_UPLOAD_REJECTED

    create_audit_log(
        db,
        action=action,
        organization_id=organization_id,
        resource_type="attachment",
        metadata_json={
            "file_name": file_name,
            "file_size": file_size,
            "file_type": file_type,
            "file_hash": file_hash,
            "valid": valid,
            "errors": errors,
            "duplicate_of": str(duplicate_of) if duplicate_of else None,
        },
    )

    return {
        "valid": valid,
        "errors": errors,
        "duplicate_of": duplicate_of,
    }


def _user_owns_business_record(
    db: Session,
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
    record_type: str,
    record_id: uuid.UUID,
) -> bool:
    """Check whether the user has a concrete ownership/involvement claim on a business record.

    Rules per record type:
      - patient/doctor: check audit trail for the user who created the record.
      - appointment:    check audit trail for the user who created it
                        (patient_id/doctor_id are entity IDs, not user IDs).
      - expense:        user is the submitter (submitted_by == user_id).
    """
    from app.models.audit_log import AuditLog
    from app.models.expense import Expense

    if record_type == "expense":
        exp = (
            db.query(Expense)
            .filter(
                Expense.id == record_id,
                Expense.organization_id == organization_id,
            )
            .first()
        )
        if not exp:
            return False
        return exp.submitted_by == user_id

    # For patient, doctor, and appointment records, use the audit trail
    # to determine which user created the record.
    audit_action_map = {
        "patient": "patient.create",
        "doctor": "doctor.create",
        "appointment": "appointment.create",
    }
    action = audit_action_map.get(record_type)
    if action:
        creator_log = (
            db.query(AuditLog)
            .filter(
                AuditLog.action == action,
                AuditLog.resource_type == record_type,
                AuditLog.resource_id == str(record_id),
                AuditLog.organization_id == organization_id,
            )
            .first()
        )
        if creator_log and creator_log.user_id == user_id:
            return True

    return False


def _validate_business_ownership(
    db: Session,
    attachment: AttachmentMetadata,
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
) -> None:
    """Validate that the user has a concrete ownership claim on the linked business record.

    Unlike a simple org-existence check, this verifies the *user* has a
    relationship to the record (e.g., submitted the expense, is the doctor
    on the appointment, created or is assigned to the workflow instance).
    """
    # Check approval instance linkage — user must be creator or assignee
    if attachment.approval_instance_id:
        from app.models.approval_instance import ApprovalInstance
        from app.models.task_assignment import TaskAssignment

        instance = (
            db.query(ApprovalInstance)
            .filter(
                ApprovalInstance.id == attachment.approval_instance_id,
                ApprovalInstance.organization_id == organization_id,
            )
            .first()
        )
        if not instance:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Attachment's linked workflow instance is not accessible",
            )
        # Must be the creator or an assigned task participant
        if instance.created_by != user_id:
            assigned = (
                db.query(TaskAssignment)
                .filter(
                    TaskAssignment.approval_instance_id == instance.id,
                    TaskAssignment.assigned_to_user_id == user_id,
                )
                .first()
            )
            if not assigned:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You are not involved in the linked workflow instance",
                )

    # Check generic business record linkage — user must own the record
    if attachment.business_record_type and attachment.business_record_id:
        if not _user_owns_business_record(
            db, user_id, organization_id,
            attachment.business_record_type, attachment.business_record_id,
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have ownership of the linked business record",
            )


def log_file_access(
    db: Session,
    *,
    attachment_id: uuid.UUID,
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
    access_type: str,
    ip_address: str | None = None,
) -> FileAccessLog:
    """Record a file access event and validate ownership."""
    # Verify the attachment belongs to this organization
    attachment = (
        db.query(AttachmentMetadata)
        .filter(
            AttachmentMetadata.id == attachment_id,
            AttachmentMetadata.organization_id == organization_id,
        )
        .first()
    )
    if not attachment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Attachment not found in this organization",
        )

    # Enforce business-record ownership beyond org membership
    _validate_business_ownership(db, attachment, user_id, organization_id)

    log = FileAccessLog(
        attachment_id=attachment_id,
        user_id=user_id,
        organization_id=organization_id,
        access_type=access_type,
        ip_address=ip_address,
    )
    db.add(log)
    db.commit()
    db.refresh(log)

    create_audit_log(
        db,
        action=AuditAction.FILE_ACCESS,
        user_id=user_id,
        organization_id=organization_id,
        resource_type="attachment",
        resource_id=str(attachment_id),
        metadata_json={"access_type": access_type},
        ip_address=ip_address,
    )
    return log


def list_file_access_logs(
    db: Session,
    organization_id: uuid.UUID,
    *,
    attachment_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    offset: int = 0,
    limit: int = 50,
) -> list[FileAccessLog]:
    query = db.query(FileAccessLog).filter(
        FileAccessLog.organization_id == organization_id
    )
    if attachment_id:
        query = query.filter(FileAccessLog.attachment_id == attachment_id)
    if user_id:
        query = query.filter(FileAccessLog.user_id == user_id)
    return (
        query.order_by(FileAccessLog.timestamp.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def _validate_upload_linkage(
    db: Session,
    organization_id: uuid.UUID,
    approval_instance_id: uuid.UUID | None,
    business_record_type: str | None,
    business_record_id: uuid.UUID | None,
) -> None:
    """Verify that linked records exist in the organization before persisting."""
    if approval_instance_id:
        from app.models.approval_instance import ApprovalInstance

        instance = (
            db.query(ApprovalInstance)
            .filter(
                ApprovalInstance.id == approval_instance_id,
                ApprovalInstance.organization_id == organization_id,
            )
            .first()
        )
        if not instance:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Linked approval instance not found in this organization",
            )

    if business_record_type and business_record_id:
        from app.models.patient import Patient
        from app.models.doctor import Doctor
        from app.models.appointment import Appointment
        from app.models.expense import Expense

        record_models = {
            "patient": Patient,
            "doctor": Doctor,
            "appointment": Appointment,
            "expense": Expense,
        }
        model_cls = record_models.get(business_record_type)
        if not model_cls:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unknown business record type: {business_record_type}",
            )
        record = (
            db.query(model_cls)
            .filter(
                model_cls.id == business_record_id,
                model_cls.organization_id == organization_id,
            )
            .first()
        )
        if not record:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Linked business record not found in this organization",
            )


def upload_file(
    db: Session,
    *,
    organization_id: uuid.UUID,
    uploaded_by: uuid.UUID,
    file: UploadFile,
    business_record_type: str | None = None,
    business_record_id: uuid.UUID | None = None,
    approval_instance_id: uuid.UUID | None = None,
    ip_address: str | None = None,
) -> AttachmentMetadata:
    """Upload a file: validate, persist to local storage, create metadata record."""
    # Validate linkage targets before proceeding
    _validate_upload_linkage(
        db, organization_id, approval_instance_id,
        business_record_type, business_record_id,
    )

    # Read file content
    content = file.file.read()
    file_size = len(content)
    file_name = file.filename or "unnamed"
    file_type = file.content_type or "application/octet-stream"
    file_hash = hashlib.sha256(content).hexdigest()

    # Run validation
    validation = validate_file_upload(
        db,
        organization_id=organization_id,
        file_name=file_name,
        file_size=file_size,
        file_type=file_type,
        file_hash=file_hash,
    )
    if not validation["valid"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"errors": validation["errors"]},
        )

    # If duplicate, return existing record
    if validation.get("duplicate_of"):
        existing = (
            db.query(AttachmentMetadata)
            .filter(AttachmentMetadata.id == validation["duplicate_of"])
            .first()
        )
        if existing:
            return existing

    # Persist to local storage — ignore client path components entirely
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    # Extract only the leaf filename, strip any directory traversal components
    safe_basename = os.path.basename(file_name).lstrip(".")
    # If nothing remains after sanitisation, use a generic name
    if not safe_basename:
        safe_basename = "upload"
    # Use a server-generated UUID as the primary identifier; the original
    # filename is kept only in the metadata record, not in the storage path.
    storage_name = f"{uuid.uuid4().hex}_{safe_basename}"
    storage_path = os.path.join(UPLOAD_DIR, storage_name)
    with open(storage_path, "wb") as f:
        f.write(content)

    # Create metadata record
    attachment = AttachmentMetadata(
        file_name=file_name,
        file_size=file_size,
        file_type=file_type,
        file_hash=file_hash,
        organization_id=organization_id,
        uploaded_by=uploaded_by,
        business_record_type=business_record_type,
        business_record_id=business_record_id,
        approval_instance_id=approval_instance_id,
    )
    db.add(attachment)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        # Dedup constraint hit — return existing
        existing = (
            db.query(AttachmentMetadata)
            .filter(
                AttachmentMetadata.organization_id == organization_id,
                AttachmentMetadata.file_hash == file_hash,
            )
            .first()
        )
        if existing:
            return existing
        raise
    db.refresh(attachment)

    create_audit_log(
        db,
        action=AuditAction.FILE_UPLOADED,
        user_id=uploaded_by,
        organization_id=organization_id,
        resource_type="attachment",
        resource_id=str(attachment.id),
        metadata_json={
            "file_name": file_name,
            "file_size": file_size,
            "file_type": file_type,
        },
        ip_address=ip_address,
    )
    return attachment


def _user_can_access_attachment(
    db: Session,
    attachment: AttachmentMetadata,
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
) -> bool:
    """Return True only if the user has a concrete ownership claim on this attachment.

    A user may access an attachment if they:
      1. Uploaded it themselves, OR
      2. Have a proven user-level relationship to the linked business record
         or approval instance (not merely org membership).
    If none apply, access is denied.
    """
    # Uploader always has access
    if attachment.uploaded_by == user_id:
        return True

    # Delegate to the strengthened ownership validator which checks
    # user-to-record relationships, not just org-level record existence.
    try:
        _validate_business_ownership(db, attachment, user_id, organization_id)
        # If we reach here, at least one linkage was validated for this user.
        # But if there are NO linkages at all, the validator passes vacuously —
        # deny in that case since the user is not the uploader.
        has_linkage = bool(
            attachment.approval_instance_id
            or (attachment.business_record_type and attachment.business_record_id)
        )
        return has_linkage
    except HTTPException:
        return False


def get_attachment(
    db: Session,
    attachment_id: uuid.UUID,
    organization_id: uuid.UUID,
    user_id: uuid.UUID | None = None,
) -> AttachmentMetadata:
    attachment = (
        db.query(AttachmentMetadata)
        .filter(
            AttachmentMetadata.id == attachment_id,
            AttachmentMetadata.organization_id == organization_id,
        )
        .first()
    )
    if not attachment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Attachment not found in this organization",
        )

    # Enforce object-level ownership on read
    if user_id is not None:
        if not _user_can_access_attachment(db, attachment, user_id, organization_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this attachment",
            )

    return attachment


def list_attachments(
    db: Session,
    organization_id: uuid.UUID,
    *,
    user_id: uuid.UUID | None = None,
    offset: int = 0,
    limit: int = 50,
) -> list[AttachmentMetadata]:
    query = db.query(AttachmentMetadata).filter(
        AttachmentMetadata.organization_id == organization_id
    ).order_by(AttachmentMetadata.created_at.desc())

    if user_id is None:
        return query.offset(offset).limit(limit).all()

    # Ownership-aware listing: iteratively fetch batches and post-filter
    # until the requested page is filled or no more candidates remain.
    batch_size = max(limit, 50)
    db_offset = 0
    result: list[AttachmentMetadata] = []

    while len(result) < limit:
        batch = query.offset(db_offset).limit(batch_size).all()
        if not batch:
            break
        for att in batch:
            if _user_can_access_attachment(db, att, user_id, organization_id):
                result.append(att)
                if len(result) >= limit:
                    break
        db_offset += batch_size

    return result
