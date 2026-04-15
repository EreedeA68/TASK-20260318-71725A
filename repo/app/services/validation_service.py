"""Data governance validation framework.

Supports rule types:
  - missing:    checks that required fields are non-null / non-empty
  - duplicate:  checks for duplicate values in a specified field
  - range:      checks numeric fields fall within min/max bounds
  - custom:     evaluates a JSON condition expression (reuses condition_engine)

Rule config examples:
  missing:   {"fields": ["email", "full_name"]}
  duplicate: {"field": "business_number"}
  range:     {"field": "file_size", "min": 1, "max": 20971520}
  custom:    {"condition": {"field": "status", "op": "in", "value": ["approved","rejected"]}}
"""

import logging
import uuid

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

logger = logging.getLogger("validation_service")

from app.core.constants import AuditAction, ValidationRuleType
from app.models.approval_instance import ApprovalInstance
from app.models.attachment_metadata import AttachmentMetadata
from app.models.user import User
from app.models.validation_error_log import ValidationErrorLog
from app.models.validation_rule import ValidationRule
from app.services.audit_service import create_audit_log
from app.services.condition_engine import evaluate_condition


# ── Rule CRUD ──

def create_validation_rule(
    db: Session,
    *,
    organization_id: uuid.UUID,
    entity_type: str,
    rule_type: str,
    rule_config: dict,
    description: str | None = None,
    user_id: uuid.UUID | None = None,
    ip_address: str | None = None,
) -> ValidationRule:
    rule = ValidationRule(
        organization_id=organization_id,
        entity_type=entity_type,
        rule_type=rule_type,
        rule_config=rule_config,
        description=description,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)

    create_audit_log(
        db,
        action=AuditAction.VALIDATION_RULE_CREATE,
        user_id=user_id,
        organization_id=organization_id,
        resource_type="validation_rule",
        resource_id=str(rule.id),
        metadata_json={
            "entity_type": entity_type,
            "rule_type": rule_type,
        },
        ip_address=ip_address,
    )
    return rule


def list_validation_rules(
    db: Session,
    organization_id: uuid.UUID,
    *,
    entity_type: str | None = None,
) -> list[ValidationRule]:
    query = db.query(ValidationRule).filter(
        ValidationRule.organization_id == organization_id,
        ValidationRule.is_active.is_(True),
    )
    if entity_type:
        query = query.filter(ValidationRule.entity_type == entity_type)
    return query.all()


# ── Validation execution ──

_ENTITY_FETCHERS: dict[str, type] = {
    "user": User,
    "approval_instance": ApprovalInstance,
    "attachment_metadata": AttachmentMetadata,
}


def run_validation(
    db: Session,
    organization_id: uuid.UUID,
    entity_type: str,
    *,
    user_id: uuid.UUID | None = None,
    ip_address: str | None = None,
) -> list[ValidationErrorLog]:
    """Run all active rules for an entity_type against current data."""
    rules = list_validation_rules(db, organization_id, entity_type=entity_type)
    if not rules:
        return []

    records = _fetch_records(db, organization_id, entity_type)
    errors: list[ValidationErrorLog] = []

    for rule in rules:
        rule_errors = _evaluate_rule(rule, records)
        for err in rule_errors:
            log_entry = ValidationErrorLog(
                organization_id=organization_id,
                entity_type=entity_type,
                record_id=err["record_id"],
                rule_id=rule.id,
                error_type=rule.rule_type,
                error_details=err["details"],
            )
            db.add(log_entry)
            errors.append(log_entry)

    db.commit()
    for e in errors:
        db.refresh(e)

    create_audit_log(
        db,
        action=AuditAction.VALIDATION_RUN,
        user_id=user_id,
        organization_id=organization_id,
        resource_type="validation",
        metadata_json={
            "entity_type": entity_type,
            "rules_evaluated": len(rules),
            "errors_found": len(errors),
        },
        ip_address=ip_address,
    )
    return errors


def _fetch_records(
    db: Session, organization_id: uuid.UUID, entity_type: str
) -> list[dict]:
    model = _ENTITY_FETCHERS.get(entity_type)
    if not model:
        return []

    # User model doesn't have organization_id directly
    if entity_type == "user":
        from app.models.user_organization import UserOrganization

        user_ids = [
            m.user_id
            for m in db.query(UserOrganization)
            .filter(UserOrganization.organization_id == organization_id)
            .all()
        ]
        if not user_ids:
            return []
        rows = db.query(model).filter(model.id.in_(user_ids)).all()
    else:
        rows = (
            db.query(model)
            .filter(model.organization_id == organization_id)
            .all()
        )

    return [_model_to_dict(r) for r in rows]


def _model_to_dict(obj: object) -> dict:
    d = {}
    for col in obj.__table__.columns:
        val = getattr(obj, col.key)
        d[col.key] = val
    # Always include 'id' as string for record_id references
    if "id" in d and d["id"] is not None:
        d["_record_id"] = str(d["id"])
    return d


def _evaluate_rule(rule: ValidationRule, records: list[dict]) -> list[dict]:
    """Return list of {'record_id': ..., 'details': ...} for violations."""
    config = rule.rule_config
    errors: list[dict] = []

    if rule.rule_type == ValidationRuleType.MISSING:
        fields = config.get("fields", [])
        for record in records:
            missing = [
                f for f in fields
                if record.get(f) is None or record.get(f) == ""
            ]
            if missing:
                errors.append({
                    "record_id": record.get("_record_id", "unknown"),
                    "details": {"missing_fields": missing},
                })

    elif rule.rule_type == ValidationRuleType.DUPLICATE:
        field = config.get("field")
        if field:
            seen: dict[str, list[str]] = {}
            for record in records:
                val = str(record.get(field, ""))
                rid = record.get("_record_id", "unknown")
                seen.setdefault(val, []).append(rid)
            for val, rids in seen.items():
                if len(rids) > 1:
                    for rid in rids:
                        errors.append({
                            "record_id": rid,
                            "details": {
                                "duplicate_field": field,
                                "duplicate_value": val,
                                "duplicate_count": len(rids),
                            },
                        })

    elif rule.rule_type == ValidationRuleType.RANGE:
        field = config.get("field")
        min_val = config.get("min")
        max_val = config.get("max")
        if field:
            for record in records:
                val = record.get(field)
                if val is None:
                    continue
                try:
                    num = float(val)
                except (TypeError, ValueError):
                    continue
                if (min_val is not None and num < min_val) or (
                    max_val is not None and num > max_val
                ):
                    errors.append({
                        "record_id": record.get("_record_id", "unknown"),
                        "details": {
                            "field": field,
                            "value": num,
                            "min": min_val,
                            "max": max_val,
                        },
                    })

    elif rule.rule_type == ValidationRuleType.CUSTOM:
        condition = config.get("condition")
        if condition:
            for record in records:
                if not evaluate_condition(condition, record):
                    errors.append({
                        "record_id": record.get("_record_id", "unknown"),
                        "details": {"condition": condition, "failed": True},
                    })

    return errors


# ── Error log queries ──

def list_validation_errors(
    db: Session,
    organization_id: uuid.UUID,
    *,
    entity_type: str | None = None,
    error_type: str | None = None,
    is_resolved: bool | None = None,
    offset: int = 0,
    limit: int = 50,
) -> list[ValidationErrorLog]:
    query = db.query(ValidationErrorLog).filter(
        ValidationErrorLog.organization_id == organization_id
    )
    if entity_type:
        query = query.filter(ValidationErrorLog.entity_type == entity_type)
    if error_type:
        query = query.filter(ValidationErrorLog.error_type == error_type)
    if is_resolved is not None:
        query = query.filter(ValidationErrorLog.is_resolved == is_resolved)
    return (
        query.order_by(ValidationErrorLog.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def resolve_validation_errors(
    db: Session,
    organization_id: uuid.UUID,
    error_ids: list[uuid.UUID],
    resolved_by: uuid.UUID | None = None,
    resolution_note: str | None = None,
) -> int:
    """Record resolution events for validation errors.

    Creates append-only resolution records rather than mutating the
    original error logs, preserving audit immutability.
    Also sets is_resolved on the error log for query convenience.
    """
    from app.models.validation_resolution import ValidationResolution

    errors = (
        db.query(ValidationErrorLog)
        .filter(
            ValidationErrorLog.id.in_(error_ids),
            ValidationErrorLog.organization_id == organization_id,
            ValidationErrorLog.is_resolved.is_(False),
        )
        .all()
    )

    count = 0
    for error in errors:
        resolution = ValidationResolution(
            error_log_id=error.id,
            organization_id=organization_id,
            resolved_by=resolved_by,
            resolution_note=resolution_note,
        )
        db.add(resolution)
        error.is_resolved = True
        count += 1

    db.commit()
    return count
