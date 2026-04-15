import logging
import re
import uuid

from sqlalchemy import desc
from sqlalchemy.orm import Session

logger = logging.getLogger("audit_service")

from app.models.audit_log import AuditLog

# Fields that may contain PII and should be sanitized in audit metadata
_SENSITIVE_KEYS = {"email", "phone", "id_number", "full_name", "contact", "ssn"}

# Regex patterns for detecting PII values
_EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")


def _sanitize_value(key: str, value):
    """Sanitize a single metadata value if it contains or represents PII."""
    if value is None:
        return value

    # Redact known sensitive keys
    if key.lower() in _SENSITIVE_KEYS:
        if isinstance(value, str) and len(value) > 0:
            return "***"
        return "***"

    # Detect email patterns in string values
    if isinstance(value, str) and _EMAIL_PATTERN.search(value):
        return _EMAIL_PATTERN.sub("***@***.***", value)

    return value


def _sanitize_metadata(metadata: dict | None) -> dict | None:
    """Remove or mask PII from audit metadata before storage.

    Strips sensitive fields (email, phone, id_number, full_name) and redacts
    any values that look like email addresses to prevent accidental PII leakage
    into the audit trail.
    """
    if not metadata:
        return metadata

    sanitized = {}
    for key, value in metadata.items():
        if isinstance(value, dict):
            sanitized[key] = _sanitize_metadata(value)
        elif isinstance(value, list):
            sanitized[key] = [
                _sanitize_metadata(item) if isinstance(item, dict) else _sanitize_value(key, item)
                for item in value
            ]
        else:
            sanitized[key] = _sanitize_value(key, value)
    return sanitized


def _to_uuid(val) -> uuid.UUID | None:
    """Coerce a value to uuid.UUID if it isn't already (handles SQLite string storage)."""
    if val is None:
        return None
    if isinstance(val, uuid.UUID):
        return val
    return uuid.UUID(str(val))


def create_audit_log(
    db: Session,
    *,
    action: str,
    user_id: uuid.UUID | None = None,
    organization_id: uuid.UUID | None = None,
    resource_type: str | None = None,
    resource_id: str | None = None,
    metadata_json: dict | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        user_id=_to_uuid(user_id),
        organization_id=_to_uuid(organization_id),
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        metadata_json=_sanitize_metadata(metadata_json),
        ip_address=ip_address,
        user_agent=user_agent,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def list_audit_logs(
    db: Session,
    *,
    organization_id: uuid.UUID,
    action: str | None = None,
    user_id: uuid.UUID | None = None,
    offset: int = 0,
    limit: int = 50,
) -> list[AuditLog]:
    query = db.query(AuditLog).filter(AuditLog.organization_id == organization_id)
    if action:
        query = query.filter(AuditLog.action == action)
    if user_id:
        query = query.filter(AuditLog.user_id == user_id)
    return query.order_by(desc(AuditLog.timestamp)).offset(offset).limit(limit).all()
