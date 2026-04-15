"""Precomputed operational analytics.

Generates daily metric snapshots per organization:
  - workflow_instance_count:    total instances created on that date
  - workflow_approved_count:    instances that reached 'approved'
  - workflow_rejected_count:    instances that reached 'rejected'
  - sla_compliance_rate:        % of completed instances finished before deadline
  - avg_completion_hours:       average hours from creation to completion
  - task_approval_ratio:        approved / total completed tasks
  - user_activity_count:        distinct users with audit activity
  - org_workload_pending:       currently pending/in-progress instances
"""

import logging
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func as sqlfunc
from sqlalchemy.orm import Session

logger = logging.getLogger("metrics_service")

from app.core.constants import AuditAction, InstanceStatus, TaskStatus
from app.models.appointment import Appointment
from app.models.approval_instance import ApprovalInstance
from app.models.audit_log import AuditLog
from app.models.expense import Expense
from app.models.metric_snapshot import MetricSnapshot
from app.models.patient import Patient
from app.models.task_assignment import TaskAssignment
from app.services.audit_service import create_audit_log


def generate_daily_snapshot(
    db: Session, organization_id: uuid.UUID, target_date: date
) -> list[MetricSnapshot]:
    """Compute and persist all metrics for a single org + date. Idempotent."""
    # Delete existing snapshots for this org+date to allow re-run
    db.query(MetricSnapshot).filter(
        MetricSnapshot.organization_id == organization_id,
        MetricSnapshot.metric_date == target_date,
    ).delete(synchronize_session=False)
    db.flush()

    day_start = datetime(
        target_date.year, target_date.month, target_date.day, tzinfo=timezone.utc
    )
    day_end = day_start + timedelta(days=1)

    snapshots: list[MetricSnapshot] = []

    def _add(name: str, value: float, metadata: dict | None = None) -> None:
        s = MetricSnapshot(
            organization_id=organization_id,
            metric_date=target_date,
            metric_name=name,
            metric_value=value,
            metric_metadata=metadata,
        )
        db.add(s)
        snapshots.append(s)

    # ── Instance counts ──
    instances_created = (
        db.query(sqlfunc.count(ApprovalInstance.id))
        .filter(
            ApprovalInstance.organization_id == organization_id,
            ApprovalInstance.created_at >= day_start,
            ApprovalInstance.created_at < day_end,
        )
        .scalar()
    ) or 0
    _add("workflow_instance_count", float(instances_created))

    approved = (
        db.query(sqlfunc.count(ApprovalInstance.id))
        .filter(
            ApprovalInstance.organization_id == organization_id,
            ApprovalInstance.status == InstanceStatus.APPROVED,
            ApprovalInstance.updated_at >= day_start,
            ApprovalInstance.updated_at < day_end,
        )
        .scalar()
    ) or 0
    _add("workflow_approved_count", float(approved))

    rejected = (
        db.query(sqlfunc.count(ApprovalInstance.id))
        .filter(
            ApprovalInstance.organization_id == organization_id,
            ApprovalInstance.status == InstanceStatus.REJECTED,
            ApprovalInstance.updated_at >= day_start,
            ApprovalInstance.updated_at < day_end,
        )
        .scalar()
    ) or 0
    _add("workflow_rejected_count", float(rejected))

    # ── SLA compliance ──
    completed_with_deadline = (
        db.query(ApprovalInstance)
        .filter(
            ApprovalInstance.organization_id == organization_id,
            ApprovalInstance.status.in_([
                InstanceStatus.APPROVED,
                InstanceStatus.REJECTED,
            ]),
            ApprovalInstance.deadline_at.isnot(None),
            ApprovalInstance.updated_at >= day_start,
            ApprovalInstance.updated_at < day_end,
        )
        .all()
    )
    if completed_with_deadline:
        on_time = sum(
            1 for i in completed_with_deadline if i.updated_at <= i.deadline_at
        )
        sla_rate = on_time / len(completed_with_deadline)
    else:
        sla_rate = 1.0
    _add(
        "sla_compliance_rate",
        round(sla_rate, 4),
        {"total_completed": len(completed_with_deadline)},
    )

    # ── Average completion hours ──
    completed_instances = (
        db.query(ApprovalInstance)
        .filter(
            ApprovalInstance.organization_id == organization_id,
            ApprovalInstance.status.in_([
                InstanceStatus.APPROVED,
                InstanceStatus.REJECTED,
            ]),
            ApprovalInstance.updated_at >= day_start,
            ApprovalInstance.updated_at < day_end,
        )
        .all()
    )
    if completed_instances:
        total_hours = sum(
            (i.updated_at - i.created_at).total_seconds() / 3600
            for i in completed_instances
        )
        avg_hours = total_hours / len(completed_instances)
    else:
        avg_hours = 0.0
    _add("avg_completion_hours", round(avg_hours, 2))

    # ── Task approval ratio ──
    tasks_completed = (
        db.query(TaskAssignment)
        .join(
            ApprovalInstance,
            TaskAssignment.approval_instance_id == ApprovalInstance.id,
        )
        .filter(
            ApprovalInstance.organization_id == organization_id,
            TaskAssignment.status.in_([TaskStatus.APPROVED, TaskStatus.REJECTED]),
            TaskAssignment.completed_at >= day_start,
            TaskAssignment.completed_at < day_end,
        )
        .all()
    )
    if tasks_completed:
        tasks_approved = sum(1 for t in tasks_completed if t.status == TaskStatus.APPROVED)
        ratio = tasks_approved / len(tasks_completed)
    else:
        ratio = 1.0
    _add(
        "task_approval_ratio",
        round(ratio, 4),
        {"approved": tasks_approved if tasks_completed else 0,
         "total": len(tasks_completed)},
    )

    # ── User activity ──
    distinct_users = (
        db.query(sqlfunc.count(sqlfunc.distinct(AuditLog.user_id)))
        .filter(
            AuditLog.organization_id == organization_id,
            AuditLog.timestamp >= day_start,
            AuditLog.timestamp < day_end,
            AuditLog.user_id.isnot(None),
        )
        .scalar()
    ) or 0
    _add("user_activity_count", float(distinct_users))

    # ── Org workload (current pending — not date-scoped) ──
    pending = (
        db.query(sqlfunc.count(ApprovalInstance.id))
        .filter(
            ApprovalInstance.organization_id == organization_id,
            ApprovalInstance.status.in_([
                InstanceStatus.PENDING,
                InstanceStatus.IN_PROGRESS,
            ]),
        )
        .scalar()
    ) or 0
    _add("org_workload_pending", float(pending))

    # ── Message reach: distinct users who received task assignments on that date ──
    message_reach = (
        db.query(sqlfunc.count(sqlfunc.distinct(TaskAssignment.assigned_to_user_id)))
        .join(
            ApprovalInstance,
            TaskAssignment.approval_instance_id == ApprovalInstance.id,
        )
        .filter(
            ApprovalInstance.organization_id == organization_id,
            TaskAssignment.assigned_at >= day_start,
            TaskAssignment.assigned_at < day_end,
        )
        .scalar()
    ) or 0
    _add("message_reach", float(message_reach))

    # ── Attendance anomaly: no-show / cancelled appointments as ratio ──
    total_day_appointments = (
        db.query(sqlfunc.count(Appointment.id))
        .filter(
            Appointment.organization_id == organization_id,
            Appointment.scheduled_at >= day_start,
            Appointment.scheduled_at < day_end,
        )
        .scalar()
    ) or 0

    anomaly_appointments = (
        db.query(sqlfunc.count(Appointment.id))
        .filter(
            Appointment.organization_id == organization_id,
            Appointment.scheduled_at >= day_start,
            Appointment.scheduled_at < day_end,
            Appointment.status.in_(["no_show", "cancelled"]),
        )
        .scalar()
    ) or 0

    anomaly_rate = (
        anomaly_appointments / total_day_appointments
        if total_day_appointments > 0
        else 0.0
    )
    _add(
        "attendance_anomaly_rate",
        round(anomaly_rate, 4),
        {"no_show_or_cancelled": anomaly_appointments, "total": total_day_appointments},
    )

    # ── Appointment cancellation rate ──
    cancelled = (
        db.query(sqlfunc.count(Appointment.id))
        .filter(
            Appointment.organization_id == organization_id,
            Appointment.scheduled_at >= day_start,
            Appointment.scheduled_at < day_end,
            Appointment.status == "cancelled",
        )
        .scalar()
    ) or 0
    cancel_rate = (
        cancelled / total_day_appointments
        if total_day_appointments > 0
        else 0.0
    )
    _add(
        "appointment_cancellation_rate",
        round(cancel_rate, 4),
        {"cancelled": cancelled, "total": total_day_appointments},
    )

    # ── Expense trend: total expense amount for the day ──
    day_expense_total = (
        db.query(sqlfunc.coalesce(sqlfunc.sum(Expense.amount), 0.0))
        .filter(
            Expense.organization_id == organization_id,
            Expense.expense_date == target_date,
        )
        .scalar()
    ) or 0.0
    day_expense_count = (
        db.query(sqlfunc.count(Expense.id))
        .filter(
            Expense.organization_id == organization_id,
            Expense.expense_date == target_date,
        )
        .scalar()
    ) or 0
    _add(
        "daily_expense_total",
        round(float(day_expense_total), 2),
        {"count": day_expense_count},
    )

    # ── Patient registration rate ──
    new_patients = (
        db.query(sqlfunc.count(Patient.id))
        .filter(
            Patient.organization_id == organization_id,
            Patient.created_at >= day_start,
            Patient.created_at < day_end,
        )
        .scalar()
    ) or 0
    _add("patient_registration_count", float(new_patients))

    db.commit()

    create_audit_log(
        db,
        action=AuditAction.METRICS_SNAPSHOT,
        organization_id=organization_id,
        resource_type="metric_snapshot",
        metadata_json={
            "target_date": target_date.isoformat(),
            "metrics_count": len(snapshots),
        },
    )
    return snapshots


def get_metric_snapshots(
    db: Session,
    organization_id: uuid.UUID,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    metric_name: str | None = None,
    offset: int = 0,
    limit: int = 100,
) -> list[MetricSnapshot]:
    query = db.query(MetricSnapshot).filter(
        MetricSnapshot.organization_id == organization_id
    )
    if date_from:
        query = query.filter(MetricSnapshot.metric_date >= date_from)
    if date_to:
        query = query.filter(MetricSnapshot.metric_date <= date_to)
    if metric_name:
        query = query.filter(MetricSnapshot.metric_name == metric_name)
    return (
        query.order_by(MetricSnapshot.metric_date.desc(), MetricSnapshot.metric_name)
        .offset(offset)
        .limit(limit)
        .all()
    )


def get_latest_summary(
    db: Session, organization_id: uuid.UUID
) -> list[dict]:
    """Return the most recent value for each metric name."""
    from sqlalchemy import distinct

    names = (
        db.query(distinct(MetricSnapshot.metric_name))
        .filter(MetricSnapshot.organization_id == organization_id)
        .all()
    )
    results = []
    for (name,) in names:
        latest = (
            db.query(MetricSnapshot)
            .filter(
                MetricSnapshot.organization_id == organization_id,
                MetricSnapshot.metric_name == name,
            )
            .order_by(MetricSnapshot.metric_date.desc())
            .first()
        )
        if latest:
            results.append({
                "metric_name": latest.metric_name,
                "latest_value": latest.metric_value,
                "metric_date": latest.metric_date,
                "metric_metadata": latest.metric_metadata,
            })
    return results
