"""Advanced operational search and dashboard endpoints.

Provides CRUD and filtered search across patients, doctors,
appointments, and expenses, plus a dashboard summary.
Responses are masked per the caller's role.
"""

import uuid
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.organization import validate_org_membership
from app.dependencies.permissions import PermissionRequired
from app.models.role import Role
from app.models.user import User
from app.models.user_role import UserRole
from app.schemas.search import (
    AppointmentCreateRequest,
    AppointmentResponse,
    DashboardSummary,
    DoctorCreateRequest,
    DoctorResponse,
    ExpenseCreateRequest,
    ExpenseResponse,
    PatientCreateRequest,
    PatientResponse,
)
from app.services.masking_service import mask_response_fields
from app.services.search_service import (
    create_appointment,
    create_doctor,
    create_expense,
    create_patient,
    get_dashboard_summary,
    search_appointments,
    search_doctors,
    search_expenses,
    search_patients,
)

router = APIRouter(prefix="/search", tags=["Operational Search & Dashboard"])


def _resolve_masking_role(
    db: Session, user_id: uuid.UUID, organization_id: uuid.UUID
) -> str:
    """Determine the most-restrictive role for response masking.

    When a user holds multiple roles, masking must use the role that applies
    the strictest desensitization to avoid leaking sensitive data through
    the less-restrictive role.  Restrictiveness order (most first):
    auditor > user > reviewer > admin.
    """
    user_roles = (
        db.query(Role.name)
        .join(UserRole, UserRole.role_id == Role.id)
        .filter(
            UserRole.user_id == user_id,
            UserRole.organization_id == organization_id,
        )
        .all()
    )
    role_names = {r[0] for r in user_roles}
    # Most restrictive first
    for rp in ["auditor", "user", "reviewer", "admin"]:
        if rp in role_names:
            return rp
    return "user"


def _mask_single(record, schema_cls, role: str) -> dict:
    """Serialize a single ORM object through its schema then apply role masking."""
    data = schema_cls.model_validate(record).model_dump(mode="json")
    return mask_response_fields(data, role)


def _mask_list(records, schema_cls, role: str) -> list[dict]:
    """Serialize ORM objects through their schema then apply role masking."""
    return [_mask_single(rec, schema_cls, role) for rec in records]


# ── Patients ──

@router.post(
    "/patients",
    status_code=201,
    dependencies=[Depends(PermissionRequired("patient", "create"))],
)
def add_patient(
    payload: PatientCreateRequest,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    patient = create_patient(
        db,
        organization_id=organization_id,
        full_name=payload.full_name,
        date_of_birth=payload.date_of_birth,
        gender=payload.gender,
        phone=payload.phone,
        email=payload.email,
        address=payload.address,
        medical_record_number=payload.medical_record_number,
    )
    role = _resolve_masking_role(db, current_user.id, organization_id)
    return _mask_single(patient, PatientResponse, role)


@router.get(
    "/patients",
    dependencies=[Depends(PermissionRequired("patient", "read"))],
)
def list_patients(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    name: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    gender: Optional[str] = Query(None),
    mrn: Optional[str] = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    records = search_patients(
        db,
        organization_id,
        name=name,
        status_filter=status,
        gender=gender,
        mrn=mrn,
        offset=offset,
        limit=limit,
    )
    role = _resolve_masking_role(db, current_user.id, organization_id)
    return _mask_list(records, PatientResponse, role)


# ── Doctors ──

@router.post(
    "/doctors",
    status_code=201,
    dependencies=[Depends(PermissionRequired("doctor", "create"))],
)
def add_doctor(
    payload: DoctorCreateRequest,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doctor = create_doctor(
        db,
        organization_id=organization_id,
        full_name=payload.full_name,
        specialization=payload.specialization,
        license_number=payload.license_number,
        phone=payload.phone,
        email=payload.email,
        department=payload.department,
    )
    role = _resolve_masking_role(db, current_user.id, organization_id)
    return _mask_single(doctor, DoctorResponse, role)


@router.get(
    "/doctors",
    dependencies=[Depends(PermissionRequired("doctor", "read"))],
)
def list_doctors(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    name: Optional[str] = Query(None),
    specialization: Optional[str] = Query(None),
    department: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    records = search_doctors(
        db,
        organization_id,
        name=name,
        specialization=specialization,
        department=department,
        status_filter=status,
        offset=offset,
        limit=limit,
    )
    role = _resolve_masking_role(db, current_user.id, organization_id)
    return _mask_list(records, DoctorResponse, role)


# ── Appointments ──

@router.post(
    "/appointments",
    response_model=AppointmentResponse,
    status_code=201,
    dependencies=[Depends(PermissionRequired("appointment", "create"))],
)
def add_appointment(
    payload: AppointmentCreateRequest,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Appointments have no PII fields — response_model serialisation is sufficient
    return create_appointment(
        db,
        organization_id=organization_id,
        patient_id=payload.patient_id,
        doctor_id=payload.doctor_id,
        scheduled_at=payload.scheduled_at,
        duration_minutes=payload.duration_minutes,
        appointment_type=payload.appointment_type,
        notes=payload.notes,
        created_by=current_user.id,
    )


@router.get(
    "/appointments",
    response_model=list[AppointmentResponse],
    dependencies=[Depends(PermissionRequired("appointment", "read"))],
)
def list_appointments(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    patient_id: Optional[uuid.UUID] = Query(None),
    doctor_id: Optional[uuid.UUID] = Query(None),
    status: Optional[str] = Query(None),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    appointment_type: Optional[str] = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return search_appointments(
        db,
        organization_id,
        patient_id=patient_id,
        doctor_id=doctor_id,
        status_filter=status,
        date_from=date_from,
        date_to=date_to,
        appointment_type=appointment_type,
        offset=offset,
        limit=limit,
    )


# ── Expenses ──

@router.post(
    "/expenses",
    response_model=ExpenseResponse,
    status_code=201,
    dependencies=[Depends(PermissionRequired("expense", "create"))],
)
def add_expense(
    payload: ExpenseCreateRequest,
    organization_id: uuid.UUID = Depends(validate_org_membership),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Expenses have no PII fields — response_model serialisation is sufficient
    return create_expense(
        db,
        organization_id=organization_id,
        submitted_by=current_user.id,
        category=payload.category,
        description=payload.description,
        amount=payload.amount,
        currency=payload.currency,
        expense_date=payload.expense_date,
        vendor=payload.vendor,
        department=payload.department,
    )


@router.get(
    "/expenses",
    response_model=list[ExpenseResponse],
    dependencies=[Depends(PermissionRequired("expense", "read"))],
)
def list_expense_records(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    category: Optional[str] = Query(None),
    department: Optional[str] = Query(None),
    approval_status: Optional[str] = Query(None),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    min_amount: Optional[float] = Query(None),
    max_amount: Optional[float] = Query(None),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return search_expenses(
        db,
        organization_id,
        category=category,
        department=department,
        approval_status=approval_status,
        date_from=date_from,
        date_to=date_to,
        min_amount=min_amount,
        max_amount=max_amount,
        offset=offset,
        limit=limit,
    )


# ── Dashboard ──

@router.get(
    "/dashboard",
    response_model=DashboardSummary,
    dependencies=[Depends(PermissionRequired("metrics", "read"))],
)
def dashboard(
    organization_id: uuid.UUID = Depends(validate_org_membership),
    db: Session = Depends(get_db),
):
    """Return aggregated operational dashboard metrics."""
    return get_dashboard_summary(db, organization_id)
