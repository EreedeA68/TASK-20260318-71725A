import hashlib
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

logger = logging.getLogger("auth_service")

from app.core.config import settings
from app.core.constants import AuditAction
from app.core.encryption import decrypt_value, encrypt_value
from app.core.security import create_access_token, hash_password, verify_password
from app.models.password_reset_token import PasswordResetToken
from app.models.user import User
from app.schemas.auth import UserRegisterRequest
from app.services.audit_service import create_audit_log


def register_user(
    db: Session,
    payload: UserRegisterRequest,
    ip_address: str | None = None,
) -> User:
    existing = db.query(User).filter(User.username == payload.username).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already exists",
        )

    user = User(
        username=payload.username,
        email=encrypt_value(payload.email),
        hashed_password=hash_password(payload.password),
        full_name=encrypt_value(payload.full_name) if payload.full_name else None,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    create_audit_log(
        db,
        action=AuditAction.USER_REGISTER,
        user_id=user.id,
        resource_type="user",
        resource_id=str(user.id),
        ip_address=ip_address,
    )
    return user


def _check_account_lock(user: User) -> None:
    if user.locked_until:
        locked = user.locked_until
        now = datetime.now(timezone.utc)
        # Ensure both are offset-aware for comparison
        if locked.tzinfo is None:
            locked = locked.replace(tzinfo=timezone.utc)
        if locked > now:
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail="Account is temporarily locked due to too many failed login attempts",
            )


def _record_failed_attempt(db: Session, user: User, ip_address: str | None) -> None:
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(minutes=settings.LOGIN_ATTEMPT_WINDOW_MINUTES)

    # Reset counter if outside the attempt window
    first_failed = user.first_failed_login_at
    if first_failed and first_failed.tzinfo is None:
        first_failed = first_failed.replace(tzinfo=timezone.utc)
    if first_failed is None or first_failed < window_start:
        user.failed_login_attempts = 1
        user.first_failed_login_at = now
    else:
        user.failed_login_attempts += 1

    # Lock if threshold reached
    if user.failed_login_attempts >= settings.MAX_LOGIN_ATTEMPTS:
        user.locked_until = now + timedelta(minutes=settings.ACCOUNT_LOCKOUT_MINUTES)
        db.commit()
        create_audit_log(
            db,
            action=AuditAction.USER_LOCKED,
            user_id=user.id,
            ip_address=ip_address,
            metadata_json={"reason": "too_many_failed_attempts"},
        )
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Account locked for 30 minutes due to too many failed attempts",
        )

    db.commit()
    create_audit_log(
        db,
        action=AuditAction.USER_LOGIN_FAILED,
        user_id=user.id,
        ip_address=ip_address,
    )


def login_user(
    db: Session,
    username: str,
    password: str,
    ip_address: str | None = None,
) -> str:
    user = db.query(User).filter(User.username == username).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )

    _check_account_lock(user)

    if not verify_password(password, user.hashed_password):
        _record_failed_attempt(db, user, ip_address)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        )

    # Successful login — reset counters
    user.failed_login_attempts = 0
    user.first_failed_login_at = None
    user.locked_until = None
    db.commit()

    token = create_access_token(data={"sub": str(user.id), "username": user.username})

    create_audit_log(
        db,
        action=AuditAction.USER_LOGIN,
        user_id=user.id,
        resource_type="user",
        resource_id=str(user.id),
        ip_address=ip_address,
    )
    return token


def get_user_by_id(db: Session, user_id: uuid.UUID) -> User | None:
    return db.query(User).filter(User.id == user_id).first()


def _find_user_by_email(db: Session, email: str) -> User | None:
    """Find user by email, handling encrypted storage."""
    for user in db.query(User).all():
        stored_email = decrypt_value(user.email) if user.email else None
        if stored_email and stored_email.lower() == email.lower():
            return user
    return None


def request_password_reset(
    db: Session,
    email: str | None = None,
    username: str | None = None,
    ip_address: str | None = None,
) -> dict:
    """Generate a password-reset token by email or username.

    Always returns a generic success message to avoid leaking whether
    an account exists.
    """
    user = None
    if username:
        user = db.query(User).filter(User.username == username).first()
    elif email:
        user = _find_user_by_email(db, email)
    if not user:
        return {"message": "If a matching account exists, a reset link has been sent."}

    # Invalidate any existing unused tokens for this user
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == user.id,
        PasswordResetToken.used.is_(False),
    ).update({"used": True}, synchronize_session=False)
    db.flush()

    # Generate a secure random token
    raw_token = secrets.token_urlsafe(48)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    reset_token = PasswordResetToken(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=datetime.now(timezone.utc) + timedelta(
            minutes=settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES
        ),
    )
    db.add(reset_token)
    db.commit()

    create_audit_log(
        db,
        action=AuditAction.PASSWORD_RESET_REQUESTED,
        user_id=user.id,
        resource_type="user",
        resource_id=str(user.id),
        ip_address=ip_address,
    )

    response = {
        "message": "If an account with that email exists, a reset link has been sent.",
    }

    if settings.PASSWORD_RESET_DELIVER_INLINE:
        # Offline / test / review mode: include the token in the response so
        # the flow is completable without an external email service.
        response["reset_token"] = raw_token
    else:
        # Production: deliver via secured out-of-band channel (email).
        logger.info(
            "Password reset token generated for user %s (deliver via email)",
            user.id,
        )

    return response


def confirm_password_reset(
    db: Session,
    token: str,
    new_password: str,
    ip_address: str | None = None,
) -> dict:
    """Validate the reset token and update the password."""
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()

    reset_entry = (
        db.query(PasswordResetToken)
        .filter(
            PasswordResetToken.token_hash == token_hash,
            PasswordResetToken.used.is_(False),
        )
        .first()
    )
    if not reset_entry:
        create_audit_log(
            db,
            action=AuditAction.PASSWORD_RESET_FAILED,
            metadata_json={"reason": "invalid_or_used_token"},
            ip_address=ip_address,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token",
        )

    # Check expiry
    expires = reset_entry.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        reset_entry.used = True
        db.commit()
        create_audit_log(
            db,
            action=AuditAction.PASSWORD_RESET_FAILED,
            user_id=reset_entry.user_id,
            metadata_json={"reason": "token_expired"},
            ip_address=ip_address,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token",
        )

    # Mark token as used (replay protection)
    reset_entry.used = True

    # Update password
    user = db.query(User).filter(User.id == reset_entry.user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token",
        )

    user.hashed_password = hash_password(new_password)
    # Reset lockout state
    user.failed_login_attempts = 0
    user.first_failed_login_at = None
    user.locked_until = None
    db.commit()

    create_audit_log(
        db,
        action=AuditAction.PASSWORD_RESET_COMPLETED,
        user_id=user.id,
        resource_type="user",
        resource_id=str(user.id),
        ip_address=ip_address,
    )

    return {"message": "Password has been reset successfully"}
