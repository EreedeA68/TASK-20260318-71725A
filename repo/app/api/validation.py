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
from app.schemas.validation import (
    ValidationErrorLogResponse,
    ValidationErrorResolveRequest,
    ValidationRuleCreateRequest,
    ValidationRuleResponse,
    ValidationRunRequest,
)
from app.services.validation_service import (
    create_validation_rule,
    list_validation_errors,
    list_validation_rules,
    resolve_validation_errors,
    run_validation,
)

router = APIRouter(prefix="/validation", tags=["Data Validation"])


# ── Rules ──

@router.post(
    "/rules",
    response_model=ValidationRuleResponse,
    status_code=201,
    dependencies=[Depends(PermissionRequired("validation", "create"))],
)
def create_rule(
    payload: ValidationRuleCreateRequest,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    return create_validation_rule(
        db,
        organization_id=organization_id,
        entity_type=payload.entity_type,
        rule_type=payload.rule_type,
        rule_config=payload.rule_config,
        description=payload.description,
    )


@router.get(
    "/rules",
    response_model=list[ValidationRuleResponse],
    dependencies=[Depends(PermissionRequired("validation", "read"))],
)
def list_rules(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    entity_type: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    return list_validation_rules(db, organization_id, entity_type=entity_type)


# ── Run Validation ──

@router.post(
    "/run",
    response_model=list[ValidationErrorLogResponse],
    dependencies=[Depends(PermissionRequired("validation", "create"))],
)
def trigger_validation(
    payload: ValidationRunRequest,
    request: Request,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    return run_validation(
        db,
        organization_id,
        payload.entity_type,
        user_id=current_user.id,
        ip_address=ip,
    )


# ── Error Logs ──

@router.get(
    "/errors",
    response_model=list[ValidationErrorLogResponse],
    dependencies=[Depends(PermissionRequired("validation", "read"))],
)
def list_errors(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    entity_type: Optional[str] = Query(None),
    error_type: Optional[str] = Query(None),
    is_resolved: Optional[bool] = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return list_validation_errors(
        db,
        organization_id,
        entity_type=entity_type,
        error_type=error_type,
        is_resolved=is_resolved,
        offset=offset,
        limit=limit,
    )


@router.post(
    "/errors/resolve",
    response_model=MessageResponse,
    dependencies=[Depends(PermissionRequired("validation", "create"))],
)
def resolve_errors(
    payload: ValidationErrorResolveRequest,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    count = resolve_validation_errors(db, organization_id, payload.error_ids)
    return MessageResponse(message=f"{count} error(s) resolved")
