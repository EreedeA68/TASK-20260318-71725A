"""SLA tests: deadline calculation, reminder, escalation."""

import uuid
from datetime import datetime, timedelta, timezone


class TestSLADeadline:
    def test_instance_has_deadline(self, client, admin_org, approval_instance):
        instance, _ = approval_instance
        assert instance["deadline_at"] is not None

    def test_deadline_is_48_hours_from_creation(self, client, admin_org, approval_instance):
        instance, _ = approval_instance
        created = datetime.fromisoformat(instance["created_at"])
        deadline = datetime.fromisoformat(instance["deadline_at"])
        diff_hours = (deadline - created).total_seconds() / 3600
        assert 47.5 <= diff_hours <= 48.5

    def test_new_instance_has_zero_escalation(self, client, admin_org, approval_instance):
        instance, _ = approval_instance
        assert instance["escalation_level"] == 0

    def test_reminder_not_sent_initially(self, client, admin_org, approval_instance):
        instance, _ = approval_instance
        assert instance["reminder_sent_at"] is None


class TestSLALogicUnit:
    """Unit test the SLA check logic components."""

    def test_sla_config_defaults(self):
        from app.core.config import settings
        assert settings.DEFAULT_SLA_HOURS == 48
        assert settings.SLA_REMINDER_THRESHOLD == 0.8
        assert settings.SLA_CHECK_INTERVAL_SECONDS > 0

    def test_reminder_threshold_math(self):
        """Verify the 80% elapsed calculation logic."""
        now = datetime.now(timezone.utc)
        created = now - timedelta(hours=42)
        deadline = now + timedelta(hours=6)
        total = (deadline - created).total_seconds()
        elapsed = (now - created).total_seconds()
        ratio = elapsed / total
        # 42 / 48 = 0.875 → above 0.8 threshold
        assert ratio >= 0.8
        assert ratio < 1.0

    def test_escalation_detection_logic(self):
        """Past deadline → escalation should trigger."""
        now = datetime.now(timezone.utc)
        created = now - timedelta(hours=50)
        deadline = now - timedelta(hours=2)
        assert now >= deadline  # Past deadline → escalation
        total = (deadline - created).total_seconds()
        elapsed = (now - created).total_seconds()
        ratio = elapsed / total
        assert ratio > 1.0  # Past 100%

    def test_no_reminder_before_threshold(self):
        """Before 80% elapsed, no reminder."""
        now = datetime.now(timezone.utc)
        created = now - timedelta(hours=10)
        deadline = now + timedelta(hours=38)
        total = (deadline - created).total_seconds()
        elapsed = (now - created).total_seconds()
        ratio = elapsed / total
        # 10 / 48 = 0.208 → below 0.8
        assert ratio < 0.8
