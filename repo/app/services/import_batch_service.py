"""Data import batch processing with error writeback and lineage tracing.

Import flow:
  1. Create batch → status 'pending'
  2. Process rows → validate each, create entity or record error
  3. Writeback errors to batch detail rows linked to validation error logs
  4. Lineage metadata tracks source, transformation, and destination
"""

import logging
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

logger = logging.getLogger("import_batch_service")

from app.core.constants import AuditAction
from app.models.import_batch import ImportBatch, ImportBatchDetail
from app.models.validation_error_log import ValidationErrorLog
from app.services.audit_service import create_audit_log


def create_import_batch(
    db: Session,
    *,
    organization_id: uuid.UUID,
    entity_type: str,
    source_name: str | None = None,
    imported_by: uuid.UUID | None = None,
    total_rows: int = 0,
    lineage_metadata: dict | None = None,
    ip_address: str | None = None,
) -> ImportBatch:
    batch = ImportBatch(
        organization_id=organization_id,
        entity_type=entity_type,
        source_name=source_name,
        imported_by=imported_by,
        total_rows=total_rows,
        lineage_metadata=lineage_metadata or {
            "source": source_name,
            "entity_type": entity_type,
            "created_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)

    create_audit_log(
        db,
        action=AuditAction.IMPORT_BATCH_CREATE,
        user_id=imported_by,
        organization_id=organization_id,
        resource_type="import_batch",
        resource_id=str(batch.id),
        metadata_json={
            "entity_type": entity_type,
            "source_name": source_name,
            "total_rows": total_rows,
        },
        ip_address=ip_address,
    )
    return batch


def record_batch_row_success(
    db: Session,
    *,
    batch_id: uuid.UUID,
    row_number: int,
    source_data: dict | None = None,
    created_entity_id: uuid.UUID | None = None,
) -> ImportBatchDetail:
    detail = ImportBatchDetail(
        batch_id=batch_id,
        row_number=row_number,
        status="success",
        source_data=source_data,
        created_entity_id=created_entity_id,
    )
    db.add(detail)
    return detail


def record_batch_row_error(
    db: Session,
    *,
    batch_id: uuid.UUID,
    organization_id: uuid.UUID,
    row_number: int,
    entity_type: str,
    source_data: dict | None = None,
    error_details: dict | None = None,
    rule_id: uuid.UUID | None = None,
) -> ImportBatchDetail:
    """Record a failed row and link it to a validation error log entry."""
    # Create validation error log entry
    error_log = ValidationErrorLog(
        organization_id=organization_id,
        entity_type=entity_type,
        record_id=f"batch:{batch_id}:row:{row_number}",
        rule_id=rule_id,
        error_type="import_error",
        error_details=error_details,
    )
    db.add(error_log)
    db.flush()

    detail = ImportBatchDetail(
        batch_id=batch_id,
        row_number=row_number,
        status="error",
        source_data=source_data,
        error_details=error_details,
        validation_error_id=error_log.id,
    )
    db.add(detail)
    return detail


def process_import_rows(
    db: Session,
    *,
    batch_id: uuid.UUID,
    organization_id: uuid.UUID,
    rows: list[dict],
) -> dict:
    """Process a list of row dicts against the batch's entity type.

    For each row, runs validation rules. Valid rows are recorded as success;
    invalid rows are recorded as errors with linked ValidationErrorLog entries.
    Returns a summary dict.
    """
    batch = get_import_batch(db, batch_id, organization_id)

    if batch.status not in ("pending", "processing"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Batch is already {batch.status}",
        )

    batch.status = "processing"
    if not batch.started_at:
        batch.started_at = datetime.now(timezone.utc)
    db.flush()

    # Determine existing row count for numbering
    existing_count = (
        db.query(ImportBatchDetail)
        .filter(ImportBatchDetail.batch_id == batch_id)
        .count()
    )

    results = {"total": len(rows), "success": 0, "errors": 0, "details": []}

    for idx, row_data in enumerate(rows):
        row_number = existing_count + idx + 1
        errors = _validate_import_row(row_data, batch.entity_type)

        if errors:
            record_batch_row_error(
                db,
                batch_id=batch_id,
                organization_id=organization_id,
                row_number=row_number,
                entity_type=batch.entity_type,
                source_data=row_data,
                error_details={"validation_errors": errors},
            )
            results["errors"] += 1
            results["details"].append({
                "row": row_number,
                "status": "error",
                "errors": errors,
            })
        else:
            record_batch_row_success(
                db,
                batch_id=batch_id,
                row_number=row_number,
                source_data=row_data,
            )
            results["success"] += 1
            results["details"].append({
                "row": row_number,
                "status": "success",
            })

    batch.total_rows = existing_count + len(rows)
    db.commit()
    return results


def _validate_import_row(row_data: dict, entity_type: str) -> list[str]:
    """Basic structural validation for an import row."""
    errors = []

    # Required fields per entity type
    required_fields: dict[str, list[str]] = {
        "patient": ["full_name"],
        "doctor": ["full_name"],
        "appointment": ["patient_id", "doctor_id", "scheduled_at"],
        "expense": ["category", "amount", "expense_date"],
        "user": ["username", "email"],
    }

    required = required_fields.get(entity_type, [])
    for field in required:
        if field not in row_data or row_data[field] is None or row_data[field] == "":
            errors.append(f"Missing required field: {field}")

    return errors


def complete_import_batch(
    db: Session,
    batch_id: uuid.UUID,
    organization_id: uuid.UUID,
) -> ImportBatch:
    batch = (
        db.query(ImportBatch)
        .filter(
            ImportBatch.id == batch_id,
            ImportBatch.organization_id == organization_id,
        )
        .first()
    )
    if not batch:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Import batch not found",
        )

    # Count successes and errors
    details = (
        db.query(ImportBatchDetail)
        .filter(ImportBatchDetail.batch_id == batch_id)
        .all()
    )
    batch.success_count = sum(1 for d in details if d.status == "success")
    batch.error_count = sum(1 for d in details if d.status == "error")
    batch.status = "completed" if batch.error_count == 0 else "completed_with_errors"
    batch.completed_at = datetime.now(timezone.utc)

    # Build error summary
    if batch.error_count > 0:
        batch.error_summary = {
            "total_errors": batch.error_count,
            "error_rows": [
                {"row": d.row_number, "errors": d.error_details}
                for d in details
                if d.status == "error"
            ][:100],  # Cap summary at 100 entries
        }

    # Update lineage
    if batch.lineage_metadata:
        batch.lineage_metadata = {
            **batch.lineage_metadata,
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "success_count": batch.success_count,
            "error_count": batch.error_count,
        }

    db.commit()
    db.refresh(batch)

    create_audit_log(
        db,
        action=AuditAction.IMPORT_BATCH_COMPLETE,
        organization_id=organization_id,
        resource_type="import_batch",
        resource_id=str(batch.id),
        metadata_json={
            "success_count": batch.success_count,
            "error_count": batch.error_count,
        },
    )
    return batch


def get_import_batch(
    db: Session,
    batch_id: uuid.UUID,
    organization_id: uuid.UUID,
) -> ImportBatch:
    batch = (
        db.query(ImportBatch)
        .filter(
            ImportBatch.id == batch_id,
            ImportBatch.organization_id == organization_id,
        )
        .first()
    )
    if not batch:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Import batch not found",
        )
    return batch


def list_import_batches(
    db: Session,
    organization_id: uuid.UUID,
    *,
    entity_type: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> list[ImportBatch]:
    query = db.query(ImportBatch).filter(
        ImportBatch.organization_id == organization_id
    )
    if entity_type:
        query = query.filter(ImportBatch.entity_type == entity_type)
    return (
        query.order_by(ImportBatch.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def get_batch_details(
    db: Session,
    batch_id: uuid.UUID,
    organization_id: uuid.UUID,
    *,
    status_filter: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[ImportBatchDetail]:
    # Verify batch belongs to org
    get_import_batch(db, batch_id, organization_id)
    query = db.query(ImportBatchDetail).filter(
        ImportBatchDetail.batch_id == batch_id
    )
    if status_filter:
        query = query.filter(ImportBatchDetail.status == status_filter)
    return (
        query.order_by(ImportBatchDetail.row_number)
        .offset(offset)
        .limit(limit)
        .all()
    )
