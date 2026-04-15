import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import OrmBase


# ── Patient ──

class PatientCreateRequest(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=255)
    date_of_birth: date | None = None
    gender: str | None = Field(None, max_length=20)
    phone: str | None = Field(None, max_length=50)
    email: str | None = Field(None, max_length=255)
    address: str | None = Field(None, max_length=500)
    medical_record_number: str | None = Field(None, max_length=100)


class PatientResponse(OrmBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    full_name: str
    date_of_birth: date | None
    gender: str | None
    phone: str | None
    email: str | None
    address: str | None
    medical_record_number: str | None
    status: str
    created_at: datetime

    @model_validator(mode="before")
    @classmethod
    def decrypt_fields(cls, data):
        from app.core.encryption import decrypt_value
        _FIELDS = ("phone", "email", "address")
        if hasattr(data, "__dict__"):
            vals = {f: decrypt_value(getattr(data, f)) if getattr(data, f, None) else getattr(data, f, None) for f in _FIELDS}
            d = {c.key: getattr(data, c.key) for c in data.__table__.columns}
            d.update(vals)
            return d
        if isinstance(data, dict):
            for f in _FIELDS:
                if data.get(f):
                    data[f] = decrypt_value(data[f])
        return data


# ── Doctor ──

class DoctorCreateRequest(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=255)
    specialization: str | None = Field(None, max_length=255)
    license_number: str | None = Field(None, max_length=100)
    phone: str | None = Field(None, max_length=50)
    email: str | None = Field(None, max_length=255)
    department: str | None = Field(None, max_length=255)


class DoctorResponse(OrmBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    full_name: str
    specialization: str | None
    license_number: str | None
    phone: str | None
    email: str | None
    department: str | None
    status: str
    created_at: datetime

    @model_validator(mode="before")
    @classmethod
    def decrypt_fields(cls, data):
        from app.core.encryption import decrypt_value
        _FIELDS = ("phone", "email")
        if hasattr(data, "__dict__"):
            vals = {f: decrypt_value(getattr(data, f)) if getattr(data, f, None) else getattr(data, f, None) for f in _FIELDS}
            d = {c.key: getattr(data, c.key) for c in data.__table__.columns}
            d.update(vals)
            return d
        if isinstance(data, dict):
            for f in _FIELDS:
                if data.get(f):
                    data[f] = decrypt_value(data[f])
        return data


# ── Appointment ──

class AppointmentCreateRequest(BaseModel):
    patient_id: uuid.UUID
    doctor_id: uuid.UUID
    scheduled_at: datetime
    duration_minutes: int | None = None
    appointment_type: str | None = Field(None, max_length=100)
    notes: str | None = Field(None, max_length=2000)


class AppointmentResponse(OrmBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    patient_id: uuid.UUID
    doctor_id: uuid.UUID
    scheduled_at: datetime
    duration_minutes: int | None
    appointment_type: str | None
    status: str
    notes: str | None
    created_at: datetime


# ── Expense ──

class ExpenseCreateRequest(BaseModel):
    category: str = Field(..., min_length=1, max_length=100)
    description: str | None = Field(None, max_length=500)
    amount: float = Field(..., gt=0)
    currency: str = Field("USD", max_length=10)
    expense_date: date
    vendor: str | None = Field(None, max_length=255)
    department: str | None = Field(None, max_length=255)


class ExpenseResponse(OrmBase):
    id: uuid.UUID
    organization_id: uuid.UUID
    category: str
    description: str | None
    amount: float
    currency: str
    expense_date: date
    submitted_by: uuid.UUID | None
    approval_status: str
    vendor: str | None
    department: str | None
    created_at: datetime


# ── Dashboard ──

class DashboardSummary(BaseModel):
    total_patients: int = 0
    total_doctors: int = 0
    total_appointments: int = 0
    upcoming_appointments: int = 0
    total_expenses: float = 0.0
    pending_expenses: int = 0
    appointments_today: int = 0
