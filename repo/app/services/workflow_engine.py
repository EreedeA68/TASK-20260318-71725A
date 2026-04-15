import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

logger = logging.getLogger("workflow_engine")

from app.core.config import settings
from app.core.constants import (
    ApprovalStrategy,
    AuditAction,
    InstanceStatus,
    NodeType,
    TaskStatus,
)
from app.models.approval_comment import ApprovalComment
from app.models.approval_instance import ApprovalInstance
from app.models.process_definition import ProcessDefinition
from app.models.process_node import ProcessNode
from app.models.process_transition import ProcessTransition
from app.models.task_assignment import TaskAssignment
from app.schemas.workflow import (
    ProcessDefinitionCreateRequest,
    ProcessTransitionCreateRequest,
)
from app.services.audit_service import create_audit_log
from app.services.condition_engine import evaluate_condition, validate_condition_schema


# ──────────────────────────────────────────────
#  Process Definition Management
# ──────────────────────────────────────────────


def create_process_definition(
    db: Session,
    *,
    payload: ProcessDefinitionCreateRequest,
    organization_id: uuid.UUID,
    created_by: uuid.UUID,
    ip_address: str | None = None,
) -> ProcessDefinition:
    # Determine version: max existing version + 1
    latest = (
        db.query(ProcessDefinition)
        .filter(
            ProcessDefinition.organization_id == organization_id,
            ProcessDefinition.name == payload.name,
        )
        .order_by(ProcessDefinition.version.desc())
        .first()
    )
    version = (latest.version + 1) if latest else 1

    # Validate structure: exactly one start and one end node
    node_types = [n.type for n in payload.nodes]
    if node_types.count(NodeType.START) != 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Process definition must have exactly one start node",
        )
    if node_types.count(NodeType.END) < 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Process definition must have at least one end node",
        )

    definition = ProcessDefinition(
        organization_id=organization_id,
        name=payload.name,
        type=payload.type,
        version=version,
        is_active=True,
    )
    db.add(definition)
    db.flush()

    # Create nodes — build name→node map for transition wiring
    node_map: dict[str, ProcessNode] = {}
    for node_req in payload.nodes:
        node = ProcessNode(
            process_definition_id=definition.id,
            name=node_req.name,
            type=node_req.type,
            ordering=node_req.ordering,
            config=node_req.config,
        )
        db.add(node)
        db.flush()
        node_map[node_req.name] = node

    # Validate condition expressions on transitions before persisting
    for tr in payload.transitions:
        if tr.condition_expression:
            errors = validate_condition_schema(tr.condition_expression)
            if errors:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Invalid condition on transition "
                           f"'{tr.from_node_name}' -> '{tr.to_node_name}': "
                           + "; ".join(errors),
                )

    # Create transitions
    _create_transitions(db, node_map, payload.transitions)

    db.commit()
    db.refresh(definition)

    create_audit_log(
        db,
        action=AuditAction.WORKFLOW_DEFINITION_CREATE,
        user_id=created_by,
        organization_id=organization_id,
        resource_type="process_definition",
        resource_id=str(definition.id),
        metadata_json={"name": payload.name, "version": version},
        ip_address=ip_address,
    )
    return definition


def _create_transitions(
    db: Session,
    node_map: dict[str, ProcessNode],
    transitions: list[ProcessTransitionCreateRequest],
) -> None:
    for tr in transitions:
        from_node = node_map.get(tr.from_node_name)
        to_node = node_map.get(tr.to_node_name)
        if not from_node or not to_node:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Transition references unknown node: "
                       f"'{tr.from_node_name}' -> '{tr.to_node_name}'",
            )
        transition = ProcessTransition(
            from_node_id=from_node.id,
            to_node_id=to_node.id,
            condition_expression=tr.condition_expression,
        )
        db.add(transition)


def get_process_definition(
    db: Session, definition_id: uuid.UUID, organization_id: uuid.UUID
) -> ProcessDefinition:
    defn = (
        db.query(ProcessDefinition)
        .filter(
            ProcessDefinition.id == definition_id,
            ProcessDefinition.organization_id == organization_id,
        )
        .first()
    )
    if not defn:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Process definition not found",
        )
    return defn


def list_process_definitions(
    db: Session,
    organization_id: uuid.UUID,
    *,
    process_type: str | None = None,
    active_only: bool = True,
) -> list[ProcessDefinition]:
    query = db.query(ProcessDefinition).filter(
        ProcessDefinition.organization_id == organization_id
    )
    if active_only:
        query = query.filter(ProcessDefinition.is_active.is_(True))
    if process_type:
        query = query.filter(ProcessDefinition.type == process_type)
    return query.order_by(ProcessDefinition.name, ProcessDefinition.version.desc()).all()


def get_definition_transitions(
    db: Session, definition_id: uuid.UUID
) -> list[ProcessTransition]:
    node_ids = [
        n.id
        for n in db.query(ProcessNode)
        .filter(ProcessNode.process_definition_id == definition_id)
        .all()
    ]
    if not node_ids:
        return []
    return (
        db.query(ProcessTransition)
        .filter(ProcessTransition.from_node_id.in_(node_ids))
        .all()
    )


# ──────────────────────────────────────────────
#  Approval Instance Lifecycle
# ──────────────────────────────────────────────


def _compute_idempotency_key(
    business_number: str, organization_id: uuid.UUID, window_hours: int
) -> str:
    """Compute a deterministic idempotency key for a submission window.

    The key is based on the business_number, organization_id, and the
    current time window (floored to window_hours boundaries) so that
    concurrent submissions within the same window hash to the same key.
    """
    now = datetime.now(timezone.utc)
    # Floor to the nearest window boundary
    window_epoch = int(now.timestamp()) // (window_hours * 3600)
    raw = f"{business_number}:{organization_id}:{window_epoch}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def start_approval_instance(
    db: Session,
    *,
    process_definition_id: uuid.UUID,
    organization_id: uuid.UUID,
    business_number: str,
    created_by: uuid.UUID,
    assignee_user_ids: list[uuid.UUID],
    context_data: dict | None = None,
    ip_address: str | None = None,
) -> ApprovalInstance:
    # Compute idempotency key for DB-level uniqueness guard
    idem_key = _compute_idempotency_key(
        business_number, organization_id, settings.IDEMPOTENCY_WINDOW_HOURS
    )

    # Idempotency: same business_number within window → return existing
    cutoff = datetime.now(timezone.utc) - timedelta(
        hours=settings.IDEMPOTENCY_WINDOW_HOURS
    )
    existing = (
        db.query(ApprovalInstance)
        .filter(
            ApprovalInstance.business_number == business_number,
            ApprovalInstance.organization_id == organization_id,
            ApprovalInstance.created_at >= cutoff,
        )
        .first()
    )
    if existing:
        return existing

    # Validate all assignees are members of the organization
    if assignee_user_ids:
        from app.models.user_organization import UserOrganization

        member_ids = {
            m.user_id
            for m in db.query(UserOrganization.user_id)
            .filter(
                UserOrganization.organization_id == organization_id,
                UserOrganization.user_id.in_(assignee_user_ids),
            )
            .all()
        }
        invalid = set(assignee_user_ids) - member_ids
        if invalid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Assignees not members of this organization: "
                       f"{[str(uid) for uid in invalid]}",
            )

    defn = get_process_definition(db, process_definition_id, organization_id)
    if not defn.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Process definition is not active",
        )

    # Find start node
    start_node = _find_node_by_type(db, defn.id, NodeType.START)

    now = datetime.now(timezone.utc)
    deadline = now + timedelta(hours=settings.DEFAULT_SLA_HOURS)

    instance = ApprovalInstance(
        process_definition_id=defn.id,
        organization_id=organization_id,
        status=InstanceStatus.IN_PROGRESS,
        business_number=business_number,
        created_by=created_by,
        current_node_id=start_node.id,
        context_data=context_data,
        deadline_at=deadline,
        idempotency_key=idem_key,
    )
    db.add(instance)

    try:
        db.flush()
    except IntegrityError:
        # Concurrent duplicate — another transaction won the race
        db.rollback()
        existing = (
            db.query(ApprovalInstance)
            .filter(ApprovalInstance.idempotency_key == idem_key)
            .first()
        )
        if existing:
            return existing
        raise

    # Advance past start node automatically
    _advance_from_node(db, instance, start_node, assignee_user_ids)

    db.commit()
    db.refresh(instance)

    create_audit_log(
        db,
        action=AuditAction.WORKFLOW_INSTANCE_CREATE,
        user_id=created_by,
        organization_id=organization_id,
        resource_type="approval_instance",
        resource_id=str(instance.id),
        metadata_json={
            "business_number": business_number,
            "process_definition_id": str(process_definition_id),
        },
        ip_address=ip_address,
    )
    return instance


def _find_node_by_type(
    db: Session, definition_id: uuid.UUID, node_type: NodeType
) -> ProcessNode:
    node = (
        db.query(ProcessNode)
        .filter(
            ProcessNode.process_definition_id == definition_id,
            ProcessNode.type == node_type,
        )
        .first()
    )
    if not node:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Process definition missing {node_type} node",
        )
    return node


def _advance_from_node(
    db: Session,
    instance: ApprovalInstance,
    current_node: ProcessNode,
    assignee_user_ids: list[uuid.UUID],
) -> None:
    """Evaluate outgoing transitions and move to the next node."""
    context = instance.context_data or {}
    transitions = current_node.outgoing_transitions

    next_node: ProcessNode | None = None
    for tr in transitions:
        if evaluate_condition(tr.condition_expression, context):
            next_node = tr.to_node
            break

    if next_node is None:
        # No valid transition — stay at current node (should not happen for start)
        return

    instance.current_node_id = next_node.id
    db.flush()

    if next_node.type == NodeType.END:
        instance.status = InstanceStatus.APPROVED
        db.flush()
        return

    if next_node.type == NodeType.CONDITION:
        # Condition nodes auto-advance recursively
        _advance_from_node(db, instance, next_node, assignee_user_ids)
        return

    if next_node.type == NodeType.APPROVAL:
        _create_task_assignments(db, instance, next_node, assignee_user_ids)


def _create_task_assignments(
    db: Session,
    instance: ApprovalInstance,
    node: ProcessNode,
    assignee_user_ids: list[uuid.UUID],
) -> None:
    now = datetime.now(timezone.utc)
    for user_id in assignee_user_ids:
        task = TaskAssignment(
            approval_instance_id=instance.id,
            node_id=node.id,
            assigned_to_user_id=user_id,
            status=TaskStatus.PENDING,
            assigned_at=now,
        )
        db.add(task)


# ──────────────────────────────────────────────
#  Task Approval / Rejection
# ──────────────────────────────────────────────


def approve_task(
    db: Session,
    *,
    task_id: uuid.UUID,
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
    comment: str | None = None,
    ip_address: str | None = None,
) -> TaskAssignment:
    task = _get_task_for_action(db, task_id, user_id, organization_id)

    task.status = TaskStatus.APPROVED
    task.completed_at = datetime.now(timezone.utc)
    task.comment = comment
    db.flush()

    create_audit_log(
        db,
        action=AuditAction.WORKFLOW_TASK_APPROVE,
        user_id=user_id,
        organization_id=organization_id,
        resource_type="task_assignment",
        resource_id=str(task.id),
        metadata_json={"instance_id": str(task.approval_instance_id)},
        ip_address=ip_address,
    )

    # Check if the node's approval strategy is satisfied
    _check_node_completion(db, task.approval_instance, task.node_id, organization_id)

    db.commit()
    db.refresh(task)
    return task


def reject_task(
    db: Session,
    *,
    task_id: uuid.UUID,
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
    comment: str | None = None,
    ip_address: str | None = None,
) -> TaskAssignment:
    task = _get_task_for_action(db, task_id, user_id, organization_id)

    task.status = TaskStatus.REJECTED
    task.completed_at = datetime.now(timezone.utc)
    task.comment = comment
    db.flush()

    instance = task.approval_instance
    instance.status = InstanceStatus.REJECTED
    db.flush()

    create_audit_log(
        db,
        action=AuditAction.WORKFLOW_TASK_REJECT,
        user_id=user_id,
        organization_id=organization_id,
        resource_type="task_assignment",
        resource_id=str(task.id),
        metadata_json={"instance_id": str(instance.id)},
        ip_address=ip_address,
    )

    db.commit()
    db.refresh(task)
    return task


def _get_task_for_action(
    db: Session, task_id: uuid.UUID, user_id: uuid.UUID, organization_id: uuid.UUID
) -> TaskAssignment:
    task = db.query(TaskAssignment).filter(TaskAssignment.id == task_id).first()
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task assignment not found",
        )

    instance = (
        db.query(ApprovalInstance)
        .filter(ApprovalInstance.id == task.approval_instance_id)
        .first()
    )
    if not instance or instance.organization_id != organization_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Task does not belong to this organization",
        )

    if task.assigned_to_user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not assigned to this task",
        )

    if task.status != TaskStatus.PENDING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Task already {task.status}",
        )

    if instance.status not in (InstanceStatus.PENDING, InstanceStatus.IN_PROGRESS):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Approval instance is already {instance.status}",
        )

    # Attach for later use without re-querying
    task.approval_instance = instance
    return task


def _check_node_completion(
    db: Session,
    instance: ApprovalInstance,
    node_id: uuid.UUID,
    organization_id: uuid.UUID,
) -> None:
    """Determine if the approval node's strategy is satisfied and advance."""
    node = db.query(ProcessNode).filter(ProcessNode.id == node_id).first()
    if not node:
        return

    config = node.config or {}
    strategy = ApprovalStrategy(config.get("strategy", ApprovalStrategy.ALL))

    tasks = (
        db.query(TaskAssignment)
        .filter(
            TaskAssignment.approval_instance_id == instance.id,
            TaskAssignment.node_id == node_id,
        )
        .all()
    )

    approved = [t for t in tasks if t.status == TaskStatus.APPROVED]
    total = len(tasks)

    satisfied = False
    if strategy == ApprovalStrategy.ALL:
        satisfied = len(approved) == total
    elif strategy == ApprovalStrategy.MAJORITY:
        satisfied = len(approved) > total / 2
    elif strategy == ApprovalStrategy.ANY:
        satisfied = len(approved) >= 1

    if satisfied:
        # Collect assignee ids from current tasks for potential reuse in next node
        assignee_ids = [t.assigned_to_user_id for t in tasks]

        create_audit_log(
            db,
            action=AuditAction.WORKFLOW_NODE_TRANSITION,
            user_id=None,
            organization_id=organization_id,
            resource_type="approval_instance",
            resource_id=str(instance.id),
            metadata_json={"from_node_id": str(node_id)},
        )

        _advance_from_node(db, instance, node, assignee_ids)

        if instance.status == InstanceStatus.APPROVED:
            create_audit_log(
                db,
                action=AuditAction.WORKFLOW_INSTANCE_COMPLETE,
                user_id=None,
                organization_id=organization_id,
                resource_type="approval_instance",
                resource_id=str(instance.id),
                metadata_json={"final_status": InstanceStatus.APPROVED},
            )


# ──────────────────────────────────────────────
#  Instance Queries
# ──────────────────────────────────────────────


def get_approval_instance(
    db: Session, instance_id: uuid.UUID, organization_id: uuid.UUID
) -> ApprovalInstance:
    instance = (
        db.query(ApprovalInstance)
        .filter(
            ApprovalInstance.id == instance_id,
            ApprovalInstance.organization_id == organization_id,
        )
        .first()
    )
    if not instance:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Approval instance not found",
        )
    return instance


def list_approval_instances(
    db: Session,
    organization_id: uuid.UUID,
    *,
    status_filter: str | None = None,
    created_by: uuid.UUID | None = None,
    offset: int = 0,
    limit: int = 50,
) -> list[ApprovalInstance]:
    query = db.query(ApprovalInstance).filter(
        ApprovalInstance.organization_id == organization_id
    )
    if status_filter:
        query = query.filter(ApprovalInstance.status == status_filter)
    if created_by:
        query = query.filter(ApprovalInstance.created_by == created_by)
    return (
        query.order_by(ApprovalInstance.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def list_my_tasks(
    db: Session,
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
    *,
    status_filter: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> list[TaskAssignment]:
    instance_ids = [
        ai.id
        for ai in db.query(ApprovalInstance)
        .filter(ApprovalInstance.organization_id == organization_id)
        .all()
    ]
    if not instance_ids:
        return []
    query = db.query(TaskAssignment).filter(
        TaskAssignment.assigned_to_user_id == user_id,
        TaskAssignment.approval_instance_id.in_(instance_ids),
    )
    if status_filter:
        query = query.filter(TaskAssignment.status == status_filter)
    return query.order_by(TaskAssignment.assigned_at.desc()).offset(offset).limit(limit).all()


# ──────────────────────────────────────────────
#  Comments
# ──────────────────────────────────────────────


def add_comment(
    db: Session,
    *,
    instance_id: uuid.UUID,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    content: str,
    node_id: uuid.UUID | None = None,
    ip_address: str | None = None,
) -> ApprovalComment:
    instance = get_approval_instance(db, instance_id, organization_id)

    comment = ApprovalComment(
        approval_instance_id=instance.id,
        node_id=node_id,
        user_id=user_id,
        content=content,
    )
    db.add(comment)
    db.commit()
    db.refresh(comment)

    create_audit_log(
        db,
        action=AuditAction.WORKFLOW_COMMENT_ADD,
        user_id=user_id,
        organization_id=organization_id,
        resource_type="approval_comment",
        resource_id=str(comment.id),
        metadata_json={"instance_id": str(instance_id)},
        ip_address=ip_address,
    )
    return comment


def list_comments(
    db: Session,
    instance_id: uuid.UUID,
    organization_id: uuid.UUID,
) -> list[ApprovalComment]:
    # Validate org access
    get_approval_instance(db, instance_id, organization_id)
    return (
        db.query(ApprovalComment)
        .filter(ApprovalComment.approval_instance_id == instance_id)
        .order_by(ApprovalComment.created_at.asc())
        .all()
    )
