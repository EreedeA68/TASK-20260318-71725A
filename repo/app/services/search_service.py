"""Advanced operational search and dashboard analytics.

Provides CRUD and filtered search across patients, doctors,
appointments, and expenses with organization-scoped queries.
"""

import logging
import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import func as sqlfunc
from sqlalchemy.orm import Session

logger = logging.getLogger("search_service")

from app.core.constants import AuditAction
from app.core.encryption import decrypt_value, encrypt_value
from app.models.appointment import Appointment
from app.models.doctor import Doctor
from app.models.expense import Expense
from app.models.patient import Patient
from app.services.audit_service import create_audit_log


def _check_duplicate_contact(
    db: Session,
    model_class,
    organization_id: uuid.UUID,
    field_name: str,
    plaintext_value: str,
) -> None:
    """Check for duplicate contact field by decrypting stored values.

    Because contact fields are encrypted with a non-deterministic cipher,
    we must decrypt each stored value and compare against the plaintext.
    """
    existing_records = (
        db.query(model_class)
        .filter(model_class.organization_id == organization_id)
        .all()
    )
    for record in existing_records:
        stored = getattr(record, field_name, None)
        if stored and decrypt_value(stored).lower() == plaintext_value.lower():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A record with this {field_name} already exists",
            )


# ── Patient CRUD & Search ──

def create_patient(
    db: Session,
    *,
    organization_id: uuid.UUID,
    full_name: str,
    date_of_birth: date | None = None,
    gender: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    address: str | None = None,
    medical_record_number: str | None = None,
) -> Patient:
    # Check for duplicates against plaintext before encrypting
    if email:
        _check_duplicate_contact(db, Patient, organization_id, "email", email)
    if phone:
        _check_duplicate_contact(db, Patient, organization_id, "phone", phone)

    patient = Patient(
        organization_id=organization_id,
        full_name=full_name,
        date_of_birth=date_of_birth,
        gender=gender,
        phone=encrypt_value(phone) if phone else None,
        email=encrypt_value(email) if email else None,
        address=encrypt_value(address) if address else None,
        medical_record_number=medical_record_number,
    )
    db.add(patient)
    db.commit()
    db.refresh(patient)

    create_audit_log(
        db,
        action=AuditAction.PATIENT_CREATE,
        organization_id=organization_id,
        resource_type="patient",
        resource_id=str(patient.id),
        metadata_json={"full_name": full_name},
    )
    return patient


def search_patients(
    db: Session,
    organization_id: uuid.UUID,
    *,
    name: str | None = None,
    status_filter: str | None = None,
    gender: str | None = None,
    mrn: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> list[Patient]:
    query = db.query(Patient).filter(Patient.organization_id == organization_id)
    if name:
        query = query.filter(Patient.full_name.ilike(f"%{name}%"))
    if status_filter:
        query = query.filter(Patient.status == status_filter)
    if gender:
        query = query.filter(Patient.gender == gender)
    if mrn:
        query = query.filter(Patient.medical_record_number.ilike(f"%{mrn}%"))
    return query.order_by(Patient.full_name).offset(offset).limit(limit).all()


# ── Doctor CRUD & Search ──

def create_doctor(
    db: Session,
    *,
    organization_id: uuid.UUID,
    full_name: str,
    specialization: str | None = None,
    license_number: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    department: str | None = None,
) -> Doctor:
    # Check for duplicates against plaintext before encrypting
    if email:
        _check_duplicate_contact(db, Doctor, organization_id, "email", email)
    if phone:
        _check_duplicate_contact(db, Doctor, organization_id, "phone", phone)

    doctor = Doctor(
        organization_id=organization_id,
        full_name=full_name,
        specialization=specialization,
        license_number=license_number,
        phone=encrypt_value(phone) if phone else None,
        email=encrypt_value(email) if email else None,
        department=department,
    )
    db.add(doctor)
    db.commit()
    db.refresh(doctor)

    create_audit_log(
        db,
        action=AuditAction.DOCTOR_CREATE,
        organization_id=organization_id,
        resource_type="doctor",
        resource_id=str(doctor.id),
        metadata_json={"full_name": full_name, "specialization": specialization},
    )
    return doctor


def search_doctors(
    db: Session,
    organization_id: uuid.UUID,
    *,
    name: str | None = None,
    specialization: str | None = None,
    department: str | None = None,
    status_filter: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> list[Doctor]:
    query = db.query(Doctor).filter(Doctor.organization_id == organization_id)
    if name:
        query = query.filter(Doctor.full_name.ilike(f"%{name}%"))
    if specialization:
        query = query.filter(Doctor.specialization.ilike(f"%{specialization}%"))
    if department:
        query = query.filter(Doctor.department.ilike(f"%{department}%"))
    if status_filter:
        query = query.filter(Doctor.status == status_filter)
    return query.order_by(Doctor.full_name).offset(offset).limit(limit).all()


# ── Appointment CRUD & Search ──

def create_appointment(
    db: Session,
    *,
    organization_id: uuid.UUID,
    patient_id: uuid.UUID,
    doctor_id: uuid.UUID,
    scheduled_at: datetime,
    duration_minutes: int | None = None,
    appointment_type: str | None = None,
    notes: str | None = None,
    created_by: uuid.UUID | None = None,
) -> Appointment:
    # Verify patient and doctor belong to the same org
    patient = db.query(Patient).filter(
        Patient.id == patient_id, Patient.organization_id == organization_id
    ).first()
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Patient not found in this organization",
        )
    doctor = db.query(Doctor).filter(
        Doctor.id == doctor_id, Doctor.organization_id == organization_id
    ).first()
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Doctor not found in this organization",
        )

    appointment = Appointment(
        organization_id=organization_id,
        patient_id=patient_id,
        doctor_id=doctor_id,
        scheduled_at=scheduled_at,
        duration_minutes=duration_minutes,
        appointment_type=appointment_type,
        notes=notes,
    )
    db.add(appointment)
    db.commit()
    db.refresh(appointment)

    create_audit_log(
        db,
        action=AuditAction.APPOINTMENT_CREATE,
        user_id=created_by,
        organization_id=organization_id,
        resource_type="appointment",
        resource_id=str(appointment.id),
        metadata_json={
            "patient_id": str(patient_id),
            "doctor_id": str(doctor_id),
            "scheduled_at": str(scheduled_at),
        },
    )
    return appointment


def search_appointments(
    db: Session,
    organization_id: uuid.UUID,
    *,
    patient_id: uuid.UUID | None = None,
    doctor_id: uuid.UUID | None = None,
    status_filter: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    appointment_type: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> list[Appointment]:
    query = db.query(Appointment).filter(
        Appointment.organization_id == organization_id
    )
    if patient_id:
        query = query.filter(Appointment.patient_id == patient_id)
    if doctor_id:
        query = query.filter(Appointment.doctor_id == doctor_id)
    if status_filter:
        query = query.filter(Appointment.status == status_filter)
    if date_from:
        day_start = datetime(date_from.year, date_from.month, date_from.day, tzinfo=timezone.utc)
        query = query.filter(Appointment.scheduled_at >= day_start)
    if date_to:
        day_end = datetime(date_to.year, date_to.month, date_to.day, tzinfo=timezone.utc) + timedelta(days=1)
        query = query.filter(Appointment.scheduled_at < day_end)
    if appointment_type:
        query = query.filter(Appointment.appointment_type == appointment_type)
    return (
        query.order_by(Appointment.scheduled_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


# ── Expense CRUD & Search ──

def create_expense(
    db: Session,
    *,
    organization_id: uuid.UUID,
    submitted_by: uuid.UUID,
    category: str,
    description: str | None = None,
    amount: float,
    currency: str = "USD",
    expense_date: date,
    vendor: str | None = None,
    department: str | None = None,
) -> Expense:
    expense = Expense(
        organization_id=organization_id,
        submitted_by=submitted_by,
        category=category,
        description=description,
        amount=amount,
        currency=currency,
        expense_date=expense_date,
        vendor=vendor,
        department=department,
    )
    db.add(expense)
    db.commit()
    db.refresh(expense)

    create_audit_log(
        db,
        action=AuditAction.EXPENSE_CREATE,
        user_id=submitted_by,
        organization_id=organization_id,
        resource_type="expense",
        resource_id=str(expense.id),
        metadata_json={"category": category, "amount": amount},
    )
    return expense


def search_expenses(
    db: Session,
    organization_id: uuid.UUID,
    *,
    category: str | None = None,
    department: str | None = None,
    approval_status: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
    offset: int = 0,
    limit: int = 50,
) -> list[Expense]:
    query = db.query(Expense).filter(Expense.organization_id == organization_id)
    if category:
        query = query.filter(Expense.category == category)
    if department:
        query = query.filter(Expense.department.ilike(f"%{department}%"))
    if approval_status:
        query = query.filter(Expense.approval_status == approval_status)
    if date_from:
        query = query.filter(Expense.expense_date >= date_from)
    if date_to:
        query = query.filter(Expense.expense_date <= date_to)
    if min_amount is not None:
        query = query.filter(Expense.amount >= min_amount)
    if max_amount is not None:
        query = query.filter(Expense.amount <= max_amount)
    return (
        query.order_by(Expense.expense_date.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


# ── Dashboard Summary ──

def get_dashboard_summary(
    db: Session, organization_id: uuid.UUID
) -> dict:
    """Compute operational dashboard metrics for an organization."""
    now = datetime.now(timezone.utc)
    today_start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)
    today_end = today_start + timedelta(days=1)

    total_patients = (
        db.query(sqlfunc.count(Patient.id))
        .filter(Patient.organization_id == organization_id)
        .scalar()
    ) or 0

    total_doctors = (
        db.query(sqlfunc.count(Doctor.id))
        .filter(Doctor.organization_id == organization_id)
        .scalar()
    ) or 0

    total_appointments = (
        db.query(sqlfunc.count(Appointment.id))
        .filter(Appointment.organization_id == organization_id)
        .scalar()
    ) or 0

    upcoming_appointments = (
        db.query(sqlfunc.count(Appointment.id))
        .filter(
            Appointment.organization_id == organization_id,
            Appointment.scheduled_at >= now,
            Appointment.status == "scheduled",
        )
        .scalar()
    ) or 0

    appointments_today = (
        db.query(sqlfunc.count(Appointment.id))
        .filter(
            Appointment.organization_id == organization_id,
            Appointment.scheduled_at >= today_start,
            Appointment.scheduled_at < today_end,
        )
        .scalar()
    ) or 0

    total_expenses = (
        db.query(sqlfunc.coalesce(sqlfunc.sum(Expense.amount), 0.0))
        .filter(Expense.organization_id == organization_id)
        .scalar()
    ) or 0.0

    pending_expenses = (
        db.query(sqlfunc.count(Expense.id))
        .filter(
            Expense.organization_id == organization_id,
            Expense.approval_status == "pending",
        )
        .scalar()
    ) or 0

    return {
        "total_patients": total_patients,
        "total_doctors": total_doctors,
        "total_appointments": total_appointments,
        "upcoming_appointments": upcoming_appointments,
        "total_expenses": float(total_expenses),
        "pending_expenses": pending_expenses,
        "appointments_today": appointments_today,
    }
