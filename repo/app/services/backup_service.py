"""Daily full backup and 30-day archive retention service.

Backup pipeline:
  1. Daily full backup — captures a snapshot of all org data, stores metadata
  2. Verification — checksum recorded for integrity
  3. 30-day retention — backups older than retention period are archived
  4. Archive purge — expired archives are cleaned up

All operations are audit-logged.
"""

import hashlib
import json
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import AuditAction
from app.models.backup_record import BackupRecord
from app.models.organization import Organization
from app.services.audit_service import create_audit_log

logger = logging.getLogger("backup_service")

BACKUP_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "backups")


def _ensure_backup_dir() -> str:
    """Create backup directory if it doesn't exist."""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    return BACKUP_DIR


def _dump_table(db: Session, model_class) -> list[dict]:
    """Dump all rows from a model as serializable dicts."""
    rows = db.query(model_class).all()
    result = []
    for row in rows:
        d = {}
        for col in row.__table__.columns:
            val = getattr(row, col.key)
            if isinstance(val, (uuid.UUID, datetime)):
                val = str(val)
            d[col.key] = val
        result.append(d)
    return result


def perform_daily_backup(db: Session) -> BackupRecord:
    """Execute a daily full logical backup of all database tables.

    Captures a complete JSON dump of every table in the schema, computes
    a SHA-256 checksum for integrity verification, and records metadata
    for retention tracking and restore validation.
    """
    from app.db.base import Base
    import app.models  # noqa: F401

    record = BackupRecord(
        backup_type="full",
        status="running",
        started_at=datetime.now(timezone.utc),
        retain_until=datetime.now(timezone.utc) + timedelta(
            days=settings.BACKUP_RETENTION_DAYS
        ),
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    try:
        backup_dir = _ensure_backup_dir()
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        filename = f"full_backup_{timestamp}_{record.id}.json"
        filepath = os.path.join(backup_dir, filename)

        # Full logical dump: iterate all registered models
        backup_data = {
            "backup_id": str(record.id),
            "timestamp": timestamp,
            "type": "full_logical",
            "tables": {},
            "table_row_counts": {},
        }

        for mapper in Base.registry.mappers:
            model_cls = mapper.class_
            table_name = model_cls.__tablename__
            try:
                rows = _dump_table(db, model_cls)
                backup_data["tables"][table_name] = rows
                backup_data["table_row_counts"][table_name] = len(rows)
            except Exception as table_err:
                logger.warning("Skipping table %s in backup: %s", table_name, table_err)
                backup_data["tables"][table_name] = []
                backup_data["table_row_counts"][table_name] = 0

        # Write full dump
        content = json.dumps(backup_data, default=str)
        with open(filepath, "w") as f:
            f.write(content)

        # Compute checksum for integrity verification
        checksum = hashlib.sha256(content.encode("utf-8")).hexdigest()
        file_size = os.path.getsize(filepath)

        total_rows = sum(backup_data["table_row_counts"].values())

        record.status = "completed"
        record.completed_at = datetime.now(timezone.utc)
        record.file_path = filepath
        record.file_size_bytes = file_size
        record.checksum = checksum
        record.metadata_json = {
            "type": "full_logical",
            "table_count": len(backup_data["table_row_counts"]),
            "total_rows": total_rows,
            "table_row_counts": backup_data["table_row_counts"],
            "checksum": checksum,
            "restore_verification": {
                "expected_tables": list(backup_data["table_row_counts"].keys()),
                "expected_total_rows": total_rows,
            },
        }
        db.commit()

        create_audit_log(
            db,
            action=AuditAction.BACKUP_COMPLETED,
            resource_type="backup",
            resource_id=str(record.id),
            metadata_json={
                "backup_type": "full_logical",
                "file_size": file_size,
                "checksum": checksum,
                "total_rows": total_rows,
            },
        )
        logger.info(
            "Daily backup completed: %s (%d bytes, %d tables, %d rows)",
            filename, file_size,
            len(backup_data["table_row_counts"]), total_rows,
        )

    except Exception as exc:
        record.status = "failed"
        record.error_message = str(exc)[:2000]
        record.completed_at = datetime.now(timezone.utc)
        db.commit()

        create_audit_log(
            db,
            action=AuditAction.BACKUP_FAILED,
            resource_type="backup",
            resource_id=str(record.id),
            metadata_json={"error": str(exc)[:500]},
        )
        logger.exception("Daily backup failed")

    return record


def enforce_retention_policy(db: Session) -> dict:
    """Archive backups past retention period, purge expired archives.

    Returns summary of actions taken.
    """
    now = datetime.now(timezone.utc)
    archived = 0
    purged = 0

    # Archive: mark completed backups past retention as archived
    expired_backups = (
        db.query(BackupRecord)
        .filter(
            BackupRecord.status == "completed",
            BackupRecord.is_archived.is_(False),
            BackupRecord.retain_until <= now,
        )
        .all()
    )
    for backup in expired_backups:
        backup.is_archived = True
        backup.status = "archived"
        archived += 1

    # Purge: remove archive files older than 2x retention period
    purge_cutoff = now - timedelta(days=settings.BACKUP_RETENTION_DAYS * 2)
    old_archives = (
        db.query(BackupRecord)
        .filter(
            BackupRecord.status == "archived",
            BackupRecord.completed_at <= purge_cutoff,
        )
        .all()
    )
    for archive in old_archives:
        # Remove physical file if it exists
        if archive.file_path and os.path.exists(archive.file_path):
            try:
                os.remove(archive.file_path)
            except OSError:
                logger.warning("Could not remove archive file: %s", archive.file_path)
        archive.status = "purged"
        purged += 1

    if archived or purged:
        db.commit()
        create_audit_log(
            db,
            action=AuditAction.ARCHIVE_RETENTION_ENFORCED,
            resource_type="backup",
            metadata_json={"archived": archived, "purged": purged},
        )
        logger.info("Retention policy enforced: archived=%d, purged=%d", archived, purged)

    return {"archived": archived, "purged": purged}


def list_backup_records(
    db: Session,
    *,
    backup_type: str | None = None,
    status_filter: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> list[BackupRecord]:
    query = db.query(BackupRecord)
    if backup_type:
        query = query.filter(BackupRecord.backup_type == backup_type)
    if status_filter:
        query = query.filter(BackupRecord.status == status_filter)
    return (
        query.order_by(BackupRecord.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def get_backup_record(db: Session, backup_id: uuid.UUID) -> BackupRecord | None:
    return db.query(BackupRecord).filter(BackupRecord.id == backup_id).first()
