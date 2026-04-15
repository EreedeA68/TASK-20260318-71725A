"""Controlled data export with field whitelisting and role-based restrictions.

Export flow:
  1. User requests an export → ExportJob created as 'pending'
  2. Background job picks it up → status 'processing'
  3. Data fetched, filtered to allowed fields, stored as JSON → 'done'
  4. Failures → 'failed' with error_message

All export activity is audit-logged.
"""

import logging
import uuid

logger = logging.getLogger("export_service")
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import AuditAction, ExportStatus
from app.models.approval_instance import ApprovalInstance
from app.models.export_field_policy import ExportFieldPolicy
from app.models.export_job import ExportJob
from app.models.metric_snapshot import MetricSnapshot
from app.models.organization import Organization
from app.models.process_definition import ProcessDefinition
from app.models.user import User
from app.services.audit_service import create_audit_log
from app.services.masking_service import mask_records


# ── Default field whitelists (used when no ExportFieldPolicy exists) ──
_DEFAULT_ALLOWED_FIELDS: dict[str, list[str]] = {
    "user": ["id", "username", "email", "full_name", "is_active", "created_at"],
    "organization": ["id", "name", "code", "description", "created_at"],
    "approval_instance": [
        "id", "process_definition_id", "status", "business_number",
        "created_by", "deadline_at", "escalation_level", "created_at",
    ],
    "workflow": [
        "id", "name", "type", "version", "is_active", "created_at",
    ],
    "metric": [
        "id", "metric_date", "metric_name", "metric_value",
        "metric_metadata", "created_at",
    ],
}

# Entity type → (model class, org_id field name)
_ENTITY_REGISTRY: dict[str, tuple] = {
    "user": (User, None),  # Users are cross-org; filtered via UserOrganization
    "organization": (Organization, "id"),
    "approval_instance": (ApprovalInstance, "organization_id"),
    "metric": (MetricSnapshot, "organization_id"),
}


def _get_allowed_fields(
    db: Session,
    organization_id: uuid.UUID,
    entity_type: str,
    role_name: str,
) -> list[str]:
    policy = (
        db.query(ExportFieldPolicy)
        .filter(
            ExportFieldPolicy.organization_id == organization_id,
            ExportFieldPolicy.entity_type == entity_type,
            ExportFieldPolicy.role_name == role_name,
        )
        .first()
    )
    if policy:
        return policy.allowed_fields
    return _DEFAULT_ALLOWED_FIELDS.get(entity_type, [])


def create_export_job(
    db: Session,
    *,
    organization_id: uuid.UUID,
    requested_by: uuid.UUID,
    entity_type: str,
    filters: dict | None = None,
    requester_role: str | None = None,
    ip_address: str | None = None,
) -> ExportJob:
    job = ExportJob(
        organization_id=organization_id,
        requested_by=requested_by,
        entity_type=entity_type,
        filters=filters,
        status=ExportStatus.PENDING,
        requester_role=requester_role,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    create_audit_log(
        db,
        action=AuditAction.EXPORT_REQUESTED,
        user_id=requested_by,
        organization_id=organization_id,
        resource_type="export_job",
        resource_id=str(job.id),
        metadata_json={"entity_type": entity_type, "filters": filters},
        ip_address=ip_address,
    )
    return job


def process_export_job(
    db: Session,
    job_id: uuid.UUID,
    role_name: str,
    organization_id: uuid.UUID | None = None,
) -> ExportJob:
    """Execute an export job: fetch data, apply field policy, store result."""
    query = db.query(ExportJob).filter(ExportJob.id == job_id)
    if organization_id is not None:
        query = query.filter(ExportJob.organization_id == organization_id)
    job = query.first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Export job not found"
        )

    job.status = ExportStatus.PROCESSING
    db.flush()

    try:
        allowed_fields = _get_allowed_fields(
            db, job.organization_id, job.entity_type, role_name
        )

        records = _fetch_entity_data(
            db, job.organization_id, job.entity_type, job.filters
        )

        # Apply field whitelist
        filtered = []
        for record in records[: settings.EXPORT_MAX_ROWS]:
            row = {k: v for k, v in record.items() if k in allowed_fields}
            filtered.append(row)

        # Apply role-based masking
        masked = mask_records(filtered, role_name)

        job.result_data = {"rows": masked}
        job.row_count = len(masked)
        job.status = ExportStatus.DONE
        job.completed_at = datetime.now(timezone.utc)
        db.commit()

        create_audit_log(
            db,
            action=AuditAction.EXPORT_COMPLETED,
            user_id=job.requested_by,
            organization_id=job.organization_id,
            resource_type="export_job",
            resource_id=str(job.id),
            metadata_json={"row_count": job.row_count},
        )
    except Exception as exc:
        job.status = ExportStatus.FAILED
        job.error_message = str(exc)[:2000]
        job.completed_at = datetime.now(timezone.utc)
        db.commit()

        create_audit_log(
            db,
            action=AuditAction.EXPORT_FAILED,
            user_id=job.requested_by,
            organization_id=job.organization_id,
            resource_type="export_job",
            resource_id=str(job.id),
            metadata_json={"error": job.error_message},
        )

    db.refresh(job)
    return job


def _fetch_entity_data(
    db: Session,
    organization_id: uuid.UUID,
    entity_type: str,
    filters: dict | None,
) -> list[dict]:
    """Fetch rows as dicts, scoped to organization."""
    if entity_type == "user":
        return _fetch_users(db, organization_id)
    if entity_type == "approval_instance":
        return _fetch_approval_instances(db, organization_id, filters)
    if entity_type == "metric":
        return _fetch_metrics(db, organization_id, filters)
    if entity_type == "organization":
        org = db.query(Organization).filter(Organization.id == organization_id).first()
        if org:
            return [_row_to_dict(org)]
        return []
    if entity_type == "workflow":
        return _fetch_workflows(db, organization_id, filters)
    return []


def _fetch_users(db: Session, organization_id: uuid.UUID) -> list[dict]:
    from app.models.user_organization import UserOrganization

    memberships = (
        db.query(UserOrganization)
        .filter(UserOrganization.organization_id == organization_id)
        .all()
    )
    user_ids = [m.user_id for m in memberships]
    if not user_ids:
        return []
    users = db.query(User).filter(User.id.in_(user_ids)).all()
    return [_row_to_dict(u) for u in users]


def _fetch_approval_instances(
    db: Session, organization_id: uuid.UUID, filters: dict | None
) -> list[dict]:
    query = db.query(ApprovalInstance).filter(
        ApprovalInstance.organization_id == organization_id
    )
    if filters:
        if "status" in filters:
            query = query.filter(ApprovalInstance.status == filters["status"])
    return [_row_to_dict(i) for i in query.limit(settings.EXPORT_MAX_ROWS).all()]


def _fetch_metrics(
    db: Session, organization_id: uuid.UUID, filters: dict | None
) -> list[dict]:
    query = db.query(MetricSnapshot).filter(
        MetricSnapshot.organization_id == organization_id
    )
    if filters:
        if "metric_name" in filters:
            query = query.filter(MetricSnapshot.metric_name == filters["metric_name"])
    return [_row_to_dict(m) for m in query.limit(settings.EXPORT_MAX_ROWS).all()]


def _fetch_workflows(
    db: Session, organization_id: uuid.UUID, filters: dict | None
) -> list[dict]:
    query = db.query(ProcessDefinition).filter(
        ProcessDefinition.organization_id == organization_id
    )
    if filters:
        if "type" in filters:
            query = query.filter(ProcessDefinition.type == filters["type"])
        if "is_active" in filters:
            query = query.filter(ProcessDefinition.is_active == filters["is_active"])
    return [_row_to_dict(w) for w in query.limit(settings.EXPORT_MAX_ROWS).all()]


def _row_to_dict(obj: object) -> dict:
    """Convert a SQLAlchemy model instance to a plain dict."""
    d = {}
    for col in obj.__table__.columns:
        val = getattr(obj, col.key)
        if isinstance(val, (uuid.UUID, datetime)):
            val = str(val)
        d[col.key] = val
    return d


# ── Queries ──

def get_export_job(
    db: Session, job_id: uuid.UUID, organization_id: uuid.UUID
) -> ExportJob:
    job = (
        db.query(ExportJob)
        .filter(ExportJob.id == job_id, ExportJob.organization_id == organization_id)
        .first()
    )
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Export job not found"
        )
    return job


def list_export_jobs(
    db: Session,
    organization_id: uuid.UUID,
    *,
    offset: int = 0,
    limit: int = 50,
) -> list[ExportJob]:
    return (
        db.query(ExportJob)
        .filter(ExportJob.organization_id == organization_id)
        .order_by(ExportJob.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


# ── Field policy management ──

def create_field_policy(
    db: Session,
    *,
    organization_id: uuid.UUID,
    entity_type: str,
    role_name: str,
    allowed_fields: list[str],
) -> ExportFieldPolicy:
    existing = (
        db.query(ExportFieldPolicy)
        .filter(
            ExportFieldPolicy.organization_id == organization_id,
            ExportFieldPolicy.entity_type == entity_type,
            ExportFieldPolicy.role_name == role_name,
        )
        .first()
    )
    if existing:
        existing.allowed_fields = allowed_fields
        db.commit()
        db.refresh(existing)
        create_audit_log(
            db,
            action=AuditAction.EXPORT_FIELD_POLICY_UPDATE,
            organization_id=organization_id,
            resource_type="export_field_policy",
            resource_id=str(existing.id),
            metadata_json={
                "entity_type": entity_type,
                "role_name": role_name,
                "allowed_fields": allowed_fields,
            },
        )
        return existing

    policy = ExportFieldPolicy(
        organization_id=organization_id,
        entity_type=entity_type,
        role_name=role_name,
        allowed_fields=allowed_fields,
    )
    db.add(policy)
    db.commit()
    db.refresh(policy)

    create_audit_log(
        db,
        action=AuditAction.EXPORT_FIELD_POLICY_CREATE,
        organization_id=organization_id,
        resource_type="export_field_policy",
        resource_id=str(policy.id),
        metadata_json={
            "entity_type": entity_type,
            "role_name": role_name,
            "allowed_fields": allowed_fields,
        },
    )
    return policy


def list_field_policies(
    db: Session, organization_id: uuid.UUID
) -> list[ExportFieldPolicy]:
    return (
        db.query(ExportFieldPolicy)
        .filter(ExportFieldPolicy.organization_id == organization_id)
        .all()
    )
