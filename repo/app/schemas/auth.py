import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.common import OrmBase


class UserRegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=150)
    email: str = Field(..., max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str | None = Field(None, max_length=255)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        has_letter = any(c.isalpha() for c in v)
        has_digit = any(c.isdigit() for c in v)
        if not (has_letter and has_digit):
            raise ValueError("Password must include both letters and numbers")
        return v


class UserLoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class PasswordResetRequest(BaseModel):
    email: str | None = Field(None, max_length=255)
    username: str | None = Field(None, max_length=150)

    @model_validator(mode="after")
    def require_identifier(self):
        if not self.email and not self.username:
            raise ValueError("Either email or username must be provided")
        return self


class PasswordResetConfirm(BaseModel):
    token: str
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        has_letter = any(c.isalpha() for c in v)
        has_digit = any(c.isdigit() for c in v)
        if not (has_letter and has_digit):
            raise ValueError("Password must include both letters and numbers")
        return v


class UserResponse(OrmBase):
    id: uuid.UUID
    username: str
    email: str
    full_name: str | None
    is_active: bool
    created_at: datetime

    @model_validator(mode="before")
    @classmethod
    def decrypt_sensitive_fields(cls, data):
        from app.core.encryption import decrypt_value

        # Handle both dict and ORM object
        if hasattr(data, "__dict__"):
            # SQLAlchemy model — read attributes
            email = getattr(data, "email", None)
            full_name = getattr(data, "full_name", None)
        elif isinstance(data, dict):
            email = data.get("email")
            full_name = data.get("full_name")
        else:
            return data

        decrypted_email = decrypt_value(email) if email else email
        decrypted_name = decrypt_value(full_name) if full_name else full_name

        if isinstance(data, dict):
            data["email"] = decrypted_email
            data["full_name"] = decrypted_name
        else:
            # Return dict for pydantic to consume
            return {
                "id": data.id,
                "username": data.username,
                "email": decrypted_email,
                "full_name": decrypted_name,
                "is_active": data.is_active,
                "created_at": data.created_at,
            }
        return data
