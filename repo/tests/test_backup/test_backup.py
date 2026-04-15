"""Backup service tests: daily backup execution and retention policy."""

import os
import uuid
from datetime import datetime, timedelta, timezone

from app.models.backup_record import BackupRecord
from app.services.backup_service import (
    enforce_retention_policy,
    get_backup_record,
    list_backup_records,
    perform_daily_backup,
)


class TestDailyBackup:
    def test_backup_creates_record(self, db):
        record = perform_daily_backup(db)
        assert record is not None
        assert record.id is not None
        assert record.backup_type == "full"

    def test_backup_completes_successfully(self, db):
        record = perform_daily_backup(db)
        assert record.status == "completed"
        assert record.completed_at is not None

    def test_backup_has_checksum(self, db):
        record = perform_daily_backup(db)
        assert record.checksum is not None
        assert len(record.checksum) == 64  # SHA-256 hex digest

    def test_backup_has_file_path(self, db):
        record = perform_daily_backup(db)
        assert record.file_path is not None
        assert record.file_path.endswith(".json")

    def test_backup_file_exists_on_disk(self, db):
        record = perform_daily_backup(db)
        assert os.path.exists(record.file_path)
        # Clean up
        os.remove(record.file_path)

    def test_backup_has_metadata(self, db):
        record = perform_daily_backup(db)
        assert record.metadata_json is not None
        assert "total_rows" in record.metadata_json
        assert "table_count" in record.metadata_json
        assert "checksum" in record.metadata_json
        # Clean up file
        if record.file_path and os.path.exists(record.file_path):
            os.remove(record.file_path)

    def test_backup_has_retain_until(self, db):
        record = perform_daily_backup(db)
        assert record.retain_until is not None
        # retain_until should be ~30 days from now
        now = datetime.now(timezone.utc)
        diff = record.retain_until.replace(tzinfo=timezone.utc) - now
        assert 29 <= diff.days <= 31
        if record.file_path and os.path.exists(record.file_path):
            os.remove(record.file_path)


class TestBackupRetention:
    def test_expired_backup_archived(self, db):
        """A completed backup past retain_until should be archived."""
        record = BackupRecord(
            backup_type="full",
            status="completed",
            started_at=datetime.now(timezone.utc) - timedelta(days=35),
            completed_at=datetime.now(timezone.utc) - timedelta(days=35),
            retain_until=datetime.now(timezone.utc) - timedelta(days=5),
            is_archived=False,
        )
        db.add(record)
        db.commit()
        db.refresh(record)

        result = enforce_retention_policy(db)
        assert result["archived"] >= 1

        db.refresh(record)
        assert record.is_archived is True
        assert record.status == "archived"

    def test_non_expired_backup_not_archived(self, db):
        """A backup with future retain_until should not be archived."""
        record = BackupRecord(
            backup_type="full",
            status="completed",
            started_at=datetime.now(timezone.utc),
            completed_at=datetime.now(timezone.utc),
            retain_until=datetime.now(timezone.utc) + timedelta(days=25),
            is_archived=False,
        )
        db.add(record)
        db.commit()

        result = enforce_retention_policy(db)
        db.refresh(record)
        assert record.is_archived is False
        assert record.status == "completed"


class TestBackupQueries:
    def test_list_backup_records(self, db):
        perform_daily_backup(db)
        records = list_backup_records(db)
        assert len(records) >= 1
        # Clean up files
        for r in records:
            if r.file_path and os.path.exists(r.file_path):
                os.remove(r.file_path)

    def test_get_backup_record(self, db):
        record = perform_daily_backup(db)
        fetched = get_backup_record(db, record.id)
        assert fetched is not None
        assert fetched.id == record.id
        if record.file_path and os.path.exists(record.file_path):
            os.remove(record.file_path)

    def test_get_nonexistent_backup(self, db):
        fetched = get_backup_record(db, uuid.uuid4())
        assert fetched is None
