"""Tests for audit log metadata sanitization and immutability."""

import uuid

import pytest

from app.services.audit_service import (
    _sanitize_metadata,
    _sanitize_value,
    create_audit_log,
)


class TestSanitizeMetadata:
    def test_none_metadata_passes_through(self):
        assert _sanitize_metadata(None) is None

    def test_empty_dict_passes_through(self):
        assert _sanitize_metadata({}) == {}

    def test_email_field_redacted(self):
        result = _sanitize_metadata({"email": "user@example.com"})
        assert result["email"] == "***"

    def test_phone_field_redacted(self):
        result = _sanitize_metadata({"phone": "+1234567890"})
        assert result["phone"] == "***"

    def test_full_name_field_redacted(self):
        result = _sanitize_metadata({"full_name": "John Doe"})
        assert result["full_name"] == "***"

    def test_id_number_field_redacted(self):
        result = _sanitize_metadata({"id_number": "123-45-6789"})
        assert result["id_number"] == "***"

    def test_email_pattern_in_value_redacted(self):
        result = _sanitize_metadata({"description": "Contact john@example.com for details"})
        assert "john@example.com" not in result["description"]
        assert "***@***.***" in result["description"]

    def test_non_sensitive_fields_preserved(self):
        result = _sanitize_metadata({
            "action": "user.login",
            "status": "success",
            "count": 42,
        })
        assert result["action"] == "user.login"
        assert result["status"] == "success"
        assert result["count"] == 42

    def test_nested_dict_sanitized(self):
        result = _sanitize_metadata({
            "user": {"email": "test@test.com", "role": "admin"},
        })
        assert result["user"]["email"] == "***"
        assert result["user"]["role"] == "admin"

    def test_list_values_sanitized(self):
        result = _sanitize_metadata({
            "emails": ["a@b.com", "c@d.com"],
        })
        # List items are sanitized by key name
        for item in result["emails"]:
            assert "@" not in item or "***" in item

    def test_file_hash_preserved(self):
        """file_hash is not in the sensitive keys list, so it should pass through."""
        result = _sanitize_metadata({"file_hash": "abc123def456"})
        assert result["file_hash"] == "abc123def456"

    def test_mixed_metadata(self):
        result = _sanitize_metadata({
            "file_name": "report.pdf",
            "file_size": 1024,
            "email": "admin@hospital.org",
            "errors": [],
            "valid": True,
        })
        assert result["file_name"] == "report.pdf"
        assert result["file_size"] == 1024
        assert result["email"] == "***"
        assert result["errors"] == []
        assert result["valid"] is True


class TestSanitizeValue:
    def test_none_value(self):
        assert _sanitize_value("email", None) is None

    def test_sensitive_key_redacted(self):
        assert _sanitize_value("email", "test@test.com") == "***"

    def test_normal_key_preserved(self):
        assert _sanitize_value("status", "active") == "active"


class TestAuditLogImmutability:
    def test_create_audit_log_sanitizes_metadata(self, db):
        """Audit log creation should sanitize PII from metadata."""
        log = create_audit_log(
            db,
            action="test.action",
            metadata_json={
                "email": "secret@example.com",
                "status": "ok",
            },
        )
        assert log.metadata_json["email"] == "***"
        assert log.metadata_json["status"] == "ok"

    def test_audit_log_update_blocked(self, db):
        """Attempting to update an audit log should raise RuntimeError."""
        log = create_audit_log(
            db,
            action="test.immutable",
            metadata_json={"key": "value"},
        )
        log.action = "modified"
        with pytest.raises(RuntimeError, match="immutable"):
            db.flush()
        db.rollback()

    def test_audit_log_delete_blocked(self, db):
        """Attempting to delete an audit log should raise RuntimeError."""
        log = create_audit_log(
            db,
            action="test.nodelete",
        )
        db.delete(log)
        with pytest.raises(RuntimeError, match="immutable"):
            db.flush()
        db.rollback()
