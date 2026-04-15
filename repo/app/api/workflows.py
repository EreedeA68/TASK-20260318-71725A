import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.organization import validate_org_membership
from app.dependencies.permissions import PermissionRequired
from app.models.user import User
from app.schemas.common import MessageResponse
from app.schemas.workflow import (
    ApprovalCommentCreateRequest,
    ApprovalCommentResponse,
    ApprovalInstanceCreateRequest,
    ApprovalInstanceDetailResponse,
    ApprovalInstanceResponse,
    ProcessDefinitionCreateRequest,
    ProcessDefinitionDetailResponse,
    ProcessDefinitionResponse,
    TaskActionRequest,
    TaskAssignmentResponse,
)
from app.services.workflow_engine import (
    add_comment,
    approve_task,
    create_process_definition,
    get_approval_instance,
    get_definition_transitions,
    get_process_definition,
    list_approval_instances,
    list_comments,
    list_my_tasks,
    list_process_definitions,
    reject_task,
    start_approval_instance,
)

router = APIRouter(prefix="/workflows", tags=["Workflows"])


# ─────────── Process Definitions ───────────

@router.post(
    "/definitions",
    response_model=ProcessDefinitionResponse,
    status_code=201,
    dependencies=[Depends(PermissionRequired("workflow", "create"))],
)
def create_definition(
    payload: ProcessDefinitionCreateRequest,
    request: Request,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    return create_process_definition(
        db,
        payload=payload,
        organization_id=organization_id,
        created_by=current_user.id,
        ip_address=ip,
    )


@router.get(
    "/definitions",
    response_model=list[ProcessDefinitionResponse],
    dependencies=[Depends(PermissionRequired("workflow", "read"))],
)
def list_definitions(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    process_type: Optional[str] = Query(None),
    active_only: bool = Query(True),
    db: Session = Depends(get_db),
):
    return list_process_definitions(
        db, organization_id, process_type=process_type, active_only=active_only
    )


@router.get(
    "/definitions/{definition_id}",
    response_model=ProcessDefinitionDetailResponse,
    dependencies=[Depends(PermissionRequired("workflow", "read"))],
)
def get_definition(
    definition_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    defn = get_process_definition(db, definition_id, organization_id)
    transitions = get_definition_transitions(db, definition_id)
    return ProcessDefinitionDetailResponse(
        id=defn.id,
        organization_id=defn.organization_id,
        name=defn.name,
        type=defn.type,
        version=defn.version,
        is_active=defn.is_active,
        created_at=defn.created_at,
        updated_at=defn.updated_at,
        nodes=[n for n in defn.nodes],
        transitions=transitions,
    )


# ─────────── Approval Instances ───────────

@router.post(
    "/instances",
    response_model=ApprovalInstanceResponse,
    status_code=201,
    dependencies=[Depends(PermissionRequired("workflow", "create"))],
)
def create_instance(
    payload: ApprovalInstanceCreateRequest,
    request: Request,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    return start_approval_instance(
        db,
        process_definition_id=payload.process_definition_id,
        organization_id=organization_id,
        business_number=payload.business_number,
        created_by=current_user.id,
        assignee_user_ids=payload.assignee_user_ids,
        context_data=payload.context_data,
        ip_address=ip,
    )


@router.get(
    "/instances",
    response_model=list[ApprovalInstanceResponse],
    dependencies=[Depends(PermissionRequired("workflow", "read"))],
)
def list_instances(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    status: Optional[str] = Query(None),
    created_by: Optional[uuid.UUID] = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return list_approval_instances(
        db,
        organization_id,
        status_filter=status,
        created_by=created_by,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/instances/{instance_id}",
    response_model=ApprovalInstanceDetailResponse,
    dependencies=[Depends(PermissionRequired("workflow", "read"))],
)
def get_instance(
    instance_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    return get_approval_instance(db, instance_id, organization_id)


# ─────────── Task Actions ───────────

@router.get(
    "/tasks/me",
    response_model=list[TaskAssignmentResponse],
    dependencies=[Depends(PermissionRequired("workflow", "read"))],
)
def my_tasks(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    status: Optional[str] = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return list_my_tasks(
        db,
        current_user.id,
        organization_id,
        status_filter=status,
        offset=offset,
        limit=limit,
    )


@router.post(
    "/tasks/{task_id}/approve",
    response_model=TaskAssignmentResponse,
    dependencies=[Depends(PermissionRequired("workflow", "approve"))],
)
def approve(
    task_id: uuid.UUID,
    payload: TaskActionRequest,
    request: Request,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    return approve_task(
        db,
        task_id=task_id,
        user_id=current_user.id,
        organization_id=organization_id,
        comment=payload.comment,
        ip_address=ip,
    )


@router.post(
    "/tasks/{task_id}/reject",
    response_model=TaskAssignmentResponse,
    dependencies=[Depends(PermissionRequired("workflow", "approve"))],
)
def reject(
    task_id: uuid.UUID,
    payload: TaskActionRequest,
    request: Request,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    return reject_task(
        db,
        task_id=task_id,
        user_id=current_user.id,
        organization_id=organization_id,
        comment=payload.comment,
        ip_address=ip,
    )


# ─────────── Comments ───────────

@router.post(
    "/instances/{instance_id}/comments",
    response_model=ApprovalCommentResponse,
    status_code=201,
    dependencies=[Depends(PermissionRequired("workflow", "read"))],
)
def create_comment(
    instance_id: uuid.UUID,
    payload: ApprovalCommentCreateRequest,
    request: Request,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    return add_comment(
        db,
        instance_id=instance_id,
        organization_id=organization_id,
        user_id=current_user.id,
        content=payload.content,
        node_id=payload.node_id,
        ip_address=ip,
    )


@router.get(
    "/instances/{instance_id}/comments",
    response_model=list[ApprovalCommentResponse],
    dependencies=[Depends(PermissionRequired("workflow", "read"))],
)
def get_comments(
    instance_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    return list_comments(db, instance_id, organization_id)
