import uuid
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.organization import validate_org_membership
from app.dependencies.permissions import PermissionRequired
from app.models.user import User
from app.schemas.data_dictionary import (
    DataDictionaryCreateRequest,
    DataDictionaryResponse,
    DataDictionaryUpdateRequest,
)
from app.services.data_dictionary_service import (
    create_entry,
    get_entry,
    list_entries,
    update_entry,
)

router = APIRouter(prefix="/data-dictionary", tags=["Data Dictionary"])


@router.post(
    "/",
    response_model=DataDictionaryResponse,
    status_code=201,
    dependencies=[Depends(PermissionRequired("validation", "create"))],
)
def create_data_dictionary_entry(
    payload: DataDictionaryCreateRequest,
    request: Request,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    return create_entry(
        db,
        organization_id=organization_id,
        entity_type=payload.entity_type,
        field_name=payload.field_name,
        data_type=payload.data_type,
        display_name=payload.display_name,
        description=payload.description,
        is_required=payload.is_required,
        is_sensitive=payload.is_sensitive,
        validation_rules=payload.validation_rules,
        allowed_values=payload.allowed_values,
        default_value=payload.default_value,
        owner=payload.owner,
        user_id=current_user.id,
        ip_address=ip,
    )


@router.get(
    "/",
    response_model=list[DataDictionaryResponse],
    dependencies=[Depends(PermissionRequired("validation", "read"))],
)
def list_data_dictionary(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    entity_type: Optional[str] = Query(None),
    is_sensitive: Optional[bool] = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return list_entries(
        db,
        organization_id,
        entity_type=entity_type,
        is_sensitive=is_sensitive,
        offset=offset,
        limit=limit,
    )


@router.get(
    "/{entry_id}",
    response_model=DataDictionaryResponse,
    dependencies=[Depends(PermissionRequired("validation", "read"))],
)
def get_data_dictionary_entry(
    entry_id: uuid.UUID,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    return get_entry(db, entry_id, organization_id)


@router.patch(
    "/{entry_id}",
    response_model=DataDictionaryResponse,
    dependencies=[Depends(PermissionRequired("validation", "create"))],
)
def update_data_dictionary_entry(
    entry_id: uuid.UUID,
    payload: DataDictionaryUpdateRequest,
    request: Request,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    updates = payload.model_dump(exclude_unset=True)
    return update_entry(
        db,
        entry_id=entry_id,
        organization_id=organization_id,
        updates=updates,
        user_id=current_user.id,
        ip_address=ip,
    )
