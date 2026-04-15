"""SLA background checker.

Runs periodically via asyncio task registered at app startup.
- At 80% of SLA elapsed → mark reminder_sent_at, log audit event.
- At 100% elapsed (deadline passed) → increment escalation_level, log audit event.
"""

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import AuditAction, InstanceStatus
from app.db.session import SessionLocal
from app.models.approval_instance import ApprovalInstance
from app.services.audit_service import create_audit_log

logger = logging.getLogger("sla_service")


def _check_sla(db: Session) -> None:
    """Single pass: check all in-progress instances for SLA violations."""
    now = datetime.now(timezone.utc)

    active_instances = (
        db.query(ApprovalInstance)
        .filter(
            ApprovalInstance.status.in_([
                InstanceStatus.PENDING,
                InstanceStatus.IN_PROGRESS,
            ]),
            ApprovalInstance.deadline_at.isnot(None),
        )
        .all()
    )

    for instance in active_instances:
        deadline = instance.deadline_at
        created = instance.created_at
        # Ensure timezone-aware for SQLite compatibility
        if deadline and deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        if created and created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        total_seconds = (deadline - created).total_seconds()
        elapsed_seconds = (now - created).total_seconds()

        if total_seconds <= 0:
            continue

        ratio = elapsed_seconds / total_seconds

        # Reminder at 80%
        if (
            ratio >= settings.SLA_REMINDER_THRESHOLD
            and instance.reminder_sent_at is None
        ):
            instance.reminder_sent_at = now
            db.flush()
            create_audit_log(
                db,
                action=AuditAction.WORKFLOW_SLA_REMINDER,
                organization_id=instance.organization_id,
                resource_type="approval_instance",
                resource_id=str(instance.id),
                metadata_json={
                    "elapsed_ratio": round(ratio, 3),
                    "deadline_at": deadline.isoformat(),
                },
            )
            logger.info(
                "SLA reminder for instance %s (%.0f%% elapsed)", instance.id, ratio * 100
            )

        # Escalation past deadline — with cap and cooldown
        if now >= deadline:
            # Check cap: do not escalate beyond max level
            if instance.escalation_level >= settings.SLA_MAX_ESCALATION_LEVEL:
                continue

            # Check cooldown: enforce minimum interval between escalations
            if instance.last_escalated_at is not None:
                last_esc = instance.last_escalated_at
                if last_esc.tzinfo is None:
                    last_esc = last_esc.replace(tzinfo=timezone.utc)
                seconds_since = (now - last_esc).total_seconds()
                if seconds_since < settings.SLA_ESCALATION_COOLDOWN_SECONDS:
                    continue

            instance.escalation_level += 1
            instance.last_escalated_at = now
            db.flush()
            create_audit_log(
                db,
                action=AuditAction.WORKFLOW_SLA_ESCALATION,
                organization_id=instance.organization_id,
                resource_type="approval_instance",
                resource_id=str(instance.id),
                metadata_json={
                    "escalation_level": instance.escalation_level,
                    "max_level": settings.SLA_MAX_ESCALATION_LEVEL,
                    "deadline_at": deadline.isoformat(),
                },
            )
            logger.warning(
                "SLA escalation for instance %s (level %d/%d)",
                instance.id,
                instance.escalation_level,
                settings.SLA_MAX_ESCALATION_LEVEL,
            )

    db.commit()


async def sla_background_loop() -> None:
    """Long-running async loop that periodically checks SLA deadlines."""
    logger.info(
        "SLA background loop started (interval=%ds)",
        settings.SLA_CHECK_INTERVAL_SECONDS,
    )
    while True:
        try:
            db = SessionLocal()
            try:
                _check_sla(db)
            finally:
                db.close()
        except Exception:
            logger.exception("Error in SLA background check")
        await asyncio.sleep(settings.SLA_CHECK_INTERVAL_SECONDS)
