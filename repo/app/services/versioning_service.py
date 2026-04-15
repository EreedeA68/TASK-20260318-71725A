"""Data versioning and rollback for critical entities.

Supported entity types:
  - process_definition: snapshots the definition + nodes + transitions
  - approval_instance:  snapshots the instance state + task assignments

Every major update creates a new version snapshot.
Rollback restores the entity to a prior snapshot while preserving audit history.
"""

import logging
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

logger = logging.getLogger("versioning_service")

from app.core.constants import AuditAction
from app.models.approval_instance import ApprovalInstance
from app.models.data_version import DataVersion
from app.models.process_definition import ProcessDefinition
from app.models.process_node import ProcessNode
from app.models.process_transition import ProcessTransition
from app.models.task_assignment import TaskAssignment
from app.services.audit_service import create_audit_log


def create_version_snapshot(
    db: Session,
    *,
    organization_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
    created_by: uuid.UUID | None = None,
    ip_address: str | None = None,
) -> DataVersion:
    """Capture the current state of an entity as a versioned snapshot."""
    snapshot_data = _capture_snapshot(db, entity_type, entity_id, organization_id)

    # Determine next version number
    latest = (
        db.query(DataVersion)
        .filter(
            DataVersion.entity_type == entity_type,
            DataVersion.entity_id == entity_id,
        )
        .order_by(DataVersion.version_number.desc())
        .first()
    )
    version_number = (latest.version_number + 1) if latest else 1

    version = DataVersion(
        organization_id=organization_id,
        entity_type=entity_type,
        entity_id=entity_id,
        version_number=version_number,
        snapshot_data=snapshot_data,
        created_by=created_by,
    )
    db.add(version)
    db.commit()
    db.refresh(version)

    create_audit_log(
        db,
        action=AuditAction.VERSION_SNAPSHOT,
        user_id=created_by,
        organization_id=organization_id,
        resource_type=entity_type,
        resource_id=str(entity_id),
        metadata_json={"version_number": version_number},
        ip_address=ip_address,
    )
    return version


def _capture_snapshot(
    db: Session,
    entity_type: str,
    entity_id: uuid.UUID,
    organization_id: uuid.UUID,
) -> dict:
    if entity_type == "process_definition":
        return _snapshot_process_definition(db, entity_id, organization_id)
    if entity_type == "approval_instance":
        return _snapshot_approval_instance(db, entity_id, organization_id)
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"Unsupported entity type for versioning: {entity_type}",
    )


def _obj_to_dict(obj: object) -> dict:
    d = {}
    for col in obj.__table__.columns:
        val = getattr(obj, col.key)
        if isinstance(val, (uuid.UUID, datetime)):
            val = str(val)
        d[col.key] = val
    return d


def _snapshot_process_definition(
    db: Session, entity_id: uuid.UUID, organization_id: uuid.UUID
) -> dict:
    defn = (
        db.query(ProcessDefinition)
        .filter(
            ProcessDefinition.id == entity_id,
            ProcessDefinition.organization_id == organization_id,
        )
        .first()
    )
    if not defn:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Process definition not found",
        )

    nodes = (
        db.query(ProcessNode)
        .filter(ProcessNode.process_definition_id == entity_id)
        .all()
    )
    node_ids = [n.id for n in nodes]

    transitions = []
    if node_ids:
        transitions = (
            db.query(ProcessTransition)
            .filter(ProcessTransition.from_node_id.in_(node_ids))
            .all()
        )

    return {
        "definition": _obj_to_dict(defn),
        "nodes": [_obj_to_dict(n) for n in nodes],
        "transitions": [_obj_to_dict(t) for t in transitions],
    }


def _snapshot_approval_instance(
    db: Session, entity_id: uuid.UUID, organization_id: uuid.UUID
) -> dict:
    instance = (
        db.query(ApprovalInstance)
        .filter(
            ApprovalInstance.id == entity_id,
            ApprovalInstance.organization_id == organization_id,
        )
        .first()
    )
    if not instance:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Approval instance not found",
        )

    tasks = (
        db.query(TaskAssignment)
        .filter(TaskAssignment.approval_instance_id == entity_id)
        .all()
    )

    return {
        "instance": _obj_to_dict(instance),
        "task_assignments": [_obj_to_dict(t) for t in tasks],
    }


# ── Rollback ──

def rollback_entity(
    db: Session,
    *,
    organization_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
    version_number: int,
    user_id: uuid.UUID,
    ip_address: str | None = None,
) -> DataVersion:
    """Restore an entity to a previous version snapshot."""
    version = (
        db.query(DataVersion)
        .filter(
            DataVersion.organization_id == organization_id,
            DataVersion.entity_type == entity_type,
            DataVersion.entity_id == entity_id,
            DataVersion.version_number == version_number,
        )
        .first()
    )
    if not version:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Version {version_number} not found",
        )

    # Create a snapshot of current state BEFORE rollback
    create_version_snapshot(
        db,
        organization_id=organization_id,
        entity_type=entity_type,
        entity_id=entity_id,
        created_by=user_id,
    )

    # Apply the rollback
    _apply_rollback(db, entity_type, entity_id, organization_id, version.snapshot_data)

    db.commit()

    create_audit_log(
        db,
        action=AuditAction.VERSION_ROLLBACK,
        user_id=user_id,
        organization_id=organization_id,
        resource_type=entity_type,
        resource_id=str(entity_id),
        metadata_json={
            "rolled_back_to_version": version_number,
        },
        ip_address=ip_address,
    )
    return version


def _apply_rollback(
    db: Session,
    entity_type: str,
    entity_id: uuid.UUID,
    organization_id: uuid.UUID,
    snapshot_data: dict,
) -> None:
    if entity_type == "process_definition":
        _rollback_process_definition(db, entity_id, organization_id, snapshot_data)
    elif entity_type == "approval_instance":
        _rollback_approval_instance(db, entity_id, organization_id, snapshot_data)
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Rollback not supported for: {entity_type}",
        )


def _rollback_process_definition(
    db: Session,
    entity_id: uuid.UUID,
    organization_id: uuid.UUID,
    snapshot: dict,
) -> None:
    defn = (
        db.query(ProcessDefinition)
        .filter(
            ProcessDefinition.id == entity_id,
            ProcessDefinition.organization_id == organization_id,
        )
        .first()
    )
    if not defn:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Process definition not found",
        )

    # Restore scalar fields
    defn_data = snapshot["definition"]
    defn.name = defn_data["name"]
    defn.type = defn_data["type"]
    defn.is_active = defn_data["is_active"]
    db.flush()

    # Restore nodes: delete current nodes (cascades to transitions), recreate from snapshot
    existing_nodes = (
        db.query(ProcessNode)
        .filter(ProcessNode.process_definition_id == entity_id)
        .all()
    )
    for n in existing_nodes:
        db.delete(n)
    db.flush()
    # Expunge deleted objects so the identity map is clean for re-insertion
    db.expire_all()

    node_id_map: dict[str, uuid.UUID] = {}  # old_id -> new_id
    for node_data in snapshot.get("nodes", []):
        old_id = node_data["id"]
        node = ProcessNode(
            id=uuid.UUID(old_id) if isinstance(old_id, str) else old_id,
            process_definition_id=entity_id,
            name=node_data["name"],
            type=node_data["type"],
            ordering=node_data.get("ordering", 0),
            config=node_data.get("config"),
        )
        db.add(node)
        node_id_map[str(old_id)] = node.id
    db.flush()

    # Restore transitions
    for tr_data in snapshot.get("transitions", []):
        from_id = str(tr_data["from_node_id"])
        to_id = str(tr_data["to_node_id"])
        transition = ProcessTransition(
            from_node_id=node_id_map.get(from_id, uuid.UUID(from_id)),
            to_node_id=node_id_map.get(to_id, uuid.UUID(to_id)),
            condition_expression=tr_data.get("condition_expression"),
        )
        db.add(transition)
    db.flush()


def _rollback_approval_instance(
    db: Session,
    entity_id: uuid.UUID,
    organization_id: uuid.UUID,
    snapshot: dict,
) -> None:
    instance = (
        db.query(ApprovalInstance)
        .filter(
            ApprovalInstance.id == entity_id,
            ApprovalInstance.organization_id == organization_id,
        )
        .first()
    )
    if not instance:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Approval instance not found",
        )

    # Restore scalar fields
    inst_data = snapshot["instance"]
    instance.status = inst_data["status"]
    instance.current_node_id = inst_data.get("current_node_id")
    instance.escalation_level = inst_data.get("escalation_level", 0)
    instance.deadline_at = inst_data.get("deadline_at")
    instance.reminder_sent_at = inst_data.get("reminder_sent_at")
    instance.context_data = inst_data.get("context_data")
    db.flush()

    # Restore task assignments: delete current, recreate from snapshot
    db.query(TaskAssignment).filter(
        TaskAssignment.approval_instance_id == entity_id
    ).delete(synchronize_session=False)
    db.flush()

    for task_data in snapshot.get("task_assignments", []):
        task = TaskAssignment(
            id=uuid.UUID(task_data["id"]) if isinstance(task_data["id"], str) else task_data["id"],
            approval_instance_id=entity_id,
            node_id=uuid.UUID(task_data["node_id"]) if isinstance(task_data["node_id"], str) else task_data["node_id"],
            assigned_to_user_id=uuid.UUID(task_data["assigned_to_user_id"]) if isinstance(task_data["assigned_to_user_id"], str) else task_data["assigned_to_user_id"],
            status=task_data["status"],
            assigned_at=task_data["assigned_at"],
            completed_at=task_data.get("completed_at"),
            comment=task_data.get("comment"),
        )
        db.add(task)
    db.flush()


# ── Queries ──

def list_versions(
    db: Session,
    organization_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
) -> list[DataVersion]:
    return (
        db.query(DataVersion)
        .filter(
            DataVersion.organization_id == organization_id,
            DataVersion.entity_type == entity_type,
            DataVersion.entity_id == entity_id,
        )
        .order_by(DataVersion.version_number.desc())
        .all()
    )


def get_version(
    db: Session,
    organization_id: uuid.UUID,
    version_id: uuid.UUID,
) -> DataVersion:
    version = (
        db.query(DataVersion)
        .filter(
            DataVersion.id == version_id,
            DataVersion.organization_id == organization_id,
        )
        .first()
    )
    if not version:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Version not found",
        )
    return version
