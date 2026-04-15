"""Generic background job runner with retry logic.

Manages scheduled tasks:
  - Metrics snapshot generation (daily per org)
  - Export job processing
  - Validation batch runs

Each job type is a callable. Failed jobs are retried up to MAX_RETRIES.
All failures are logged to the audit trail.
"""

import asyncio
import logging
from datetime import date, datetime, timezone
from typing import Callable

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import ExportStatus
from app.db.session import SessionLocal
from app.models.export_job import ExportJob
from app.models.organization import Organization
from app.services.audit_service import create_audit_log
from app.services.backup_service import enforce_retention_policy, perform_daily_backup
from app.services.export_service import process_export_job
from app.services.metrics_service import generate_daily_snapshot

logger = logging.getLogger("background_jobs")


async def _run_with_retry(
    fn: Callable[[Session], None],
    job_name: str,
    max_retries: int = settings.BACKGROUND_JOB_MAX_RETRIES,
) -> None:
    """Execute fn(db) with retry and exponential backoff.

    Opens and closes its own session per attempt. On failure, waits
    2^(attempt-1) seconds (1s, 2s, 4s, ...) before retrying using
    asyncio.sleep so the event loop is never blocked.
    """
    for attempt in range(1, max_retries + 1):
        db = SessionLocal()
        try:
            fn(db)
            return
        except Exception:
            logger.exception(
                "Job '%s' attempt %d/%d failed", job_name, attempt, max_retries
            )
            if attempt == max_retries:
                logger.error("Job '%s' exhausted all retries", job_name)
            else:
                backoff = 2 ** (attempt - 1)
                logger.info(
                    "Job '%s' retrying in %ds", job_name, backoff
                )
                await asyncio.sleep(backoff)
        finally:
            db.close()


def _generate_all_metrics_snapshots(db: Session) -> None:
    """Generate yesterday's metric snapshots for every organization."""
    yesterday = date.today()
    # Use yesterday so we always snapshot a complete day
    from datetime import timedelta

    target = yesterday - timedelta(days=1)

    orgs = db.query(Organization).all()
    for org in orgs:
        try:
            generate_daily_snapshot(db, org.id, target)
        except Exception:
            logger.exception(
                "Metrics snapshot failed for org %s on %s", org.id, target
            )


def _process_pending_exports(db: Session) -> None:
    """Pick up pending export jobs and process them."""
    pending_jobs = (
        db.query(ExportJob)
        .filter(ExportJob.status == ExportStatus.PENDING)
        .order_by(ExportJob.created_at.asc())
        .limit(10)
        .all()
    )
    for job in pending_jobs:
        try:
            # Use the requester's effective role persisted at job creation
            # to ensure role-based masking is applied correctly.
            role = job.requester_role or "user"
            process_export_job(db, job.id, role_name=role)
        except Exception:
            logger.exception("Export job %s processing failed", job.id)


async def governance_background_loop() -> None:
    """Long-running loop for Phase 3 background jobs."""
    logger.info(
        "Governance background loop started (interval=%ds)",
        settings.BACKGROUND_JOB_INTERVAL_SECONDS,
    )
    # Stagger metrics snapshot to run once per cycle
    metrics_counter = 0
    metrics_every = max(
        1, settings.METRICS_SNAPSHOT_INTERVAL_SECONDS // settings.BACKGROUND_JOB_INTERVAL_SECONDS
    )

    # Daily backup cadence
    backup_counter = 0
    backup_every = max(
        1, settings.BACKUP_INTERVAL_SECONDS // settings.BACKGROUND_JOB_INTERVAL_SECONDS
    )

    while True:
        try:
            # Always process pending exports
            await _run_with_retry(_process_pending_exports, "pending_exports")

            # Metrics snapshots on a slower cadence
            metrics_counter += 1
            if metrics_counter >= metrics_every:
                metrics_counter = 0
                await _run_with_retry(_generate_all_metrics_snapshots, "metrics_snapshots")

            # Daily backup and retention enforcement
            backup_counter += 1
            if backup_counter >= backup_every:
                backup_counter = 0
                await _run_with_retry(
                    lambda db: perform_daily_backup(db),
                    "daily_backup",
                )
                await _run_with_retry(
                    lambda db: enforce_retention_policy(db),
                    "retention_policy",
                )

        except Exception:
            logger.exception("Unexpected error in governance background loop")

        await asyncio.sleep(settings.BACKGROUND_JOB_INTERVAL_SECONDS)
