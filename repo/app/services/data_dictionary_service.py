"""Data dictionary management for governance.

Provides CRUD operations for data dictionary entries that define
field semantics, types, validation constraints, and ownership
across all entity types in the platform.
"""

import logging
import uuid

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

logger = logging.getLogger("data_dictionary_service")

from app.core.constants import AuditAction
from app.models.data_dictionary import DataDictionary
from app.services.audit_service import create_audit_log


def create_entry(
    db: Session,
    *,
    organization_id: uuid.UUID,
    entity_type: str,
    field_name: str,
    data_type: str,
    display_name: str | None = None,
    description: str | None = None,
    is_required: bool = False,
    is_sensitive: bool = False,
    validation_rules: dict | None = None,
    allowed_values: list | None = None,
    default_value: str | None = None,
    owner: str | None = None,
    user_id: uuid.UUID | None = None,
    ip_address: str | None = None,
) -> DataDictionary:
    # Check for duplicate
    existing = (
        db.query(DataDictionary)
        .filter(
            DataDictionary.organization_id == organization_id,
            DataDictionary.entity_type == entity_type,
            DataDictionary.field_name == field_name,
        )
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Data dictionary entry already exists for {entity_type}.{field_name}",
        )

    entry = DataDictionary(
        organization_id=organization_id,
        entity_type=entity_type,
        field_name=field_name,
        data_type=data_type,
        display_name=display_name,
        description=description,
        is_required=is_required,
        is_sensitive=is_sensitive,
        validation_rules=validation_rules,
        allowed_values=allowed_values,
        default_value=default_value,
        owner=owner,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)

    create_audit_log(
        db,
        action=AuditAction.DATA_DICTIONARY_CREATE,
        user_id=user_id,
        organization_id=organization_id,
        resource_type="data_dictionary",
        resource_id=str(entry.id),
        metadata_json={
            "entity_type": entity_type,
            "field_name": field_name,
        },
        ip_address=ip_address,
    )
    return entry


def update_entry(
    db: Session,
    *,
    entry_id: uuid.UUID,
    organization_id: uuid.UUID,
    updates: dict,
    user_id: uuid.UUID | None = None,
    ip_address: str | None = None,
) -> DataDictionary:
    entry = (
        db.query(DataDictionary)
        .filter(
            DataDictionary.id == entry_id,
            DataDictionary.organization_id == organization_id,
        )
        .first()
    )
    if not entry:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Data dictionary entry not found",
        )

    allowed_fields = {
        "display_name", "description", "data_type", "is_required",
        "is_sensitive", "validation_rules", "allowed_values",
        "default_value", "owner", "is_active",
    }
    for key, value in updates.items():
        if key in allowed_fields:
            setattr(entry, key, value)

    db.commit()
    db.refresh(entry)

    create_audit_log(
        db,
        action=AuditAction.DATA_DICTIONARY_UPDATE,
        user_id=user_id,
        organization_id=organization_id,
        resource_type="data_dictionary",
        resource_id=str(entry.id),
        metadata_json={"updated_fields": list(updates.keys())},
        ip_address=ip_address,
    )
    return entry


def list_entries(
    db: Session,
    organization_id: uuid.UUID,
    *,
    entity_type: str | None = None,
    is_sensitive: bool | None = None,
    active_only: bool = True,
    offset: int = 0,
    limit: int = 100,
) -> list[DataDictionary]:
    query = db.query(DataDictionary).filter(
        DataDictionary.organization_id == organization_id
    )
    if active_only:
        query = query.filter(DataDictionary.is_active.is_(True))
    if entity_type:
        query = query.filter(DataDictionary.entity_type == entity_type)
    if is_sensitive is not None:
        query = query.filter(DataDictionary.is_sensitive == is_sensitive)
    return (
        query.order_by(DataDictionary.entity_type, DataDictionary.field_name)
        .offset(offset)
        .limit(limit)
        .all()
    )


def get_entry(
    db: Session,
    entry_id: uuid.UUID,
    organization_id: uuid.UUID,
) -> DataDictionary:
    entry = (
        db.query(DataDictionary)
        .filter(
            DataDictionary.id == entry_id,
            DataDictionary.organization_id == organization_id,
        )
        .first()
    )
    if not entry:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Data dictionary entry not found",
        )
    return entry
