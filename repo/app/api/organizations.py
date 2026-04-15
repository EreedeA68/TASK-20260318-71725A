from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.models.user import User
from app.schemas.organization import (
    OrganizationCreateRequest,
    OrganizationJoinRequest,
    OrganizationResponse,
    UserOrganizationResponse,
)
from app.services.org_service import (
    create_organization,
    join_organization,
    list_user_organizations,
)

router = APIRouter(prefix="/organizations", tags=["Organizations"])


@router.post("/", response_model=OrganizationResponse, status_code=201)
def create_org(
    payload: OrganizationCreateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    org = create_organization(
        db,
        name=payload.name,
        code=payload.code,
        description=payload.description,
        creator_id=current_user.id,
        ip_address=ip,
    )
    return org


@router.post("/join", response_model=UserOrganizationResponse)
def join_org(
    payload: OrganizationJoinRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    membership = join_organization(
        db,
        user_id=current_user.id,
        organization_id=payload.organization_id,
        ip_address=ip,
    )
    return membership


@router.get("/", response_model=list[OrganizationResponse])
def list_my_organizations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list_user_organizations(db, current_user.id)
