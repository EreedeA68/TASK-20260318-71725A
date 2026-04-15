from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.constants import AuditAction
from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.models.user import User
from app.schemas.auth import (
    PasswordResetConfirm,
    PasswordResetRequest,
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)
from app.schemas.common import MessageResponse
from app.services.audit_service import create_audit_log
from app.services.auth_service import (
    confirm_password_reset,
    login_user,
    register_user,
    request_password_reset,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=UserResponse, status_code=201)
def register(
    payload: UserRegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    user = register_user(db, payload, ip_address=ip)
    return user


@router.post("/login", response_model=TokenResponse)
def login(
    payload: UserLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    token = login_user(db, payload.username, payload.password, ip_address=ip)
    return TokenResponse(access_token=token)


@router.post("/logout", response_model=MessageResponse)
def logout(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    create_audit_log(
        db,
        action=AuditAction.USER_LOGOUT,
        user_id=current_user.id,
        resource_type="user",
        resource_id=str(current_user.id),
    )
    # Stateless JWT — client discards the token
    return MessageResponse(message="Successfully logged out")


@router.get("/me", response_model=UserResponse)
def me(current_user: User = Depends(get_current_user)):
    return current_user


@router.post("/password-reset/request")
def password_reset_request(
    payload: PasswordResetRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Request a password reset token by email or username."""
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    return request_password_reset(
        db, email=payload.email, username=payload.username, ip_address=ip
    )


@router.post("/password-reset/confirm", response_model=MessageResponse)
def password_reset_confirm(
    payload: PasswordResetConfirm,
    request: Request,
    db: Session = Depends(get_db),
):
    """Confirm password reset using the token."""
    ip = request.state.ip_address if hasattr(request.state, "ip_address") else None
    result = confirm_password_reset(
        db, payload.token, payload.new_password, ip_address=ip
    )
    return MessageResponse(message=result["message"])
