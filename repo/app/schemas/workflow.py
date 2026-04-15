import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import OrmBase


# --------------- Process Definition ---------------

class ProcessNodeCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    type: str = Field(..., pattern=r"^(start|approval|condition|end)$")
    ordering: int = 0
    config: dict | None = None


class ProcessTransitionCreateRequest(BaseModel):
    from_node_name: str
    to_node_name: str
    condition_expression: dict | None = None


class ProcessDefinitionCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    type: str = Field(..., pattern=r"^(resource_application|credit_change)$")
    nodes: list[ProcessNodeCreateRequest] = Field(..., min_length=2)
    transitions: list[ProcessTransitionCreateRequest] = Field(..., min_length=1)


class ProcessNodeResponse(OrmBase):
    id: uuid.UUID
    name: str
    type: str
    ordering: int
    config: dict | None
    created_at: datetime


class ProcessTransitionResponse(OrmBase):
    id: uuid.UUID
    from_node_id: uuid.UUID
    to_node_id: uuid.UUID
    condition_expression: dict | None


class ProcessDefinitionResponse(OrmBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    type: str
    version: int
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ProcessDefinitionDetailResponse(ProcessDefinitionResponse):
    nodes: list[ProcessNodeResponse] = []
    transitions: list[ProcessTransitionResponse] = []


# --------------- Approval Instance ---------------

class ApprovalInstanceCreateRequest(BaseModel):
    process_definition_id: uuid.UUID
    business_number: str = Field(..., min_length=1, max_length=255)
    context_data: dict | None = None
    assignee_user_ids: list[uuid.UUID] = Field(
        ..., min_length=1, description="Users to assign the first approval task to"
    )


class ApprovalInstanceResponse(OrmBase):
    id: uuid.UUID
    process_definition_id: uuid.UUID
    organization_id: uuid.UUID
    status: str
    business_number: str
    created_by: uuid.UUID
    current_node_id: uuid.UUID | None
    context_data: dict | None
    deadline_at: datetime | None
    reminder_sent_at: datetime | None
    escalation_level: int
    last_escalated_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ApprovalInstanceDetailResponse(ApprovalInstanceResponse):
    task_assignments: list["TaskAssignmentResponse"] = []


# --------------- Task Assignment ---------------

class TaskActionRequest(BaseModel):
    comment: str | None = Field(None, max_length=2000)


class TaskAssignmentResponse(OrmBase):
    id: uuid.UUID
    approval_instance_id: uuid.UUID
    node_id: uuid.UUID
    assigned_to_user_id: uuid.UUID
    status: str
    assigned_at: datetime
    completed_at: datetime | None
    comment: str | None


# --------------- Comments ---------------

class ApprovalCommentCreateRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=5000)
    node_id: uuid.UUID | None = None


class ApprovalCommentResponse(OrmBase):
    id: uuid.UUID
    approval_instance_id: uuid.UUID
    node_id: uuid.UUID | None
    user_id: uuid.UUID
    content: str
    created_at: datetime


# Rebuild forward refs
ApprovalInstanceDetailResponse.model_rebuild()
