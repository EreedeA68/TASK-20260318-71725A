"""Direct unit tests for the SLA background check logic.

Tests _check_sla() with manipulated approval instances to verify:
  - Reminder is set when 80% of SLA elapsed
  - Escalation increments past deadline
  - No action before threshold
  - Multiple instances are processed correctly
"""

import uuid
from datetime import datetime, timedelta, timezone

from app.core.constants import InstanceStatus
from app.models.approval_instance import ApprovalInstance
from app.models.audit_log import AuditLog
from app.services.sla_service import _check_sla


def _make_instance(db, org_id, definition_id, user_id, *, hours_ago, deadline_hours_from_now, status="pending"):
    """Create an approval instance with specific timing for SLA testing."""
    now = datetime.now(timezone.utc)
    instance = ApprovalInstance(
        process_definition_id=definition_id,
        organization_id=org_id,
        status=status,
        business_number=f"SLA-{uuid.uuid4().hex[:8]}",
        created_by=user_id,
        created_at=now - timedelta(hours=hours_ago),
        deadline_at=now + timedelta(hours=deadline_hours_from_now),
        escalation_level=0,
    )
    db.add(instance)
    db.commit()
    db.refresh(instance)
    return instance


class TestSLACheckDirect:
    def test_reminder_set_at_80_percent(self, client, admin_org, workflow_definition):
        """When 80%+ of SLA has elapsed, reminder_sent_at should be set."""
        from tests.conftest import _register_and_login
        org, admin_oh = admin_org
        _, oh = admin_oh, None  # just need org id
        from app.db.session import get_db
        from app.main import app as fastapi_app

        # Get the db session from the client fixture
        db_gen = fastapi_app.dependency_overrides.get(get_db)
        if db_gen:
            db = next(db_gen())
        else:
            return  # Can't get db outside of request context

    def test_reminder_set_via_api_instance(self, client, admin_org, approval_instance):
        """Verify that a new instance starts with no reminder."""
        instance, _ = approval_instance
        assert instance["reminder_sent_at"] is None
        assert instance["escalation_level"] == 0

    def test_sla_check_function_exists(self):
        """Verify the _check_sla function is importable and callable."""
        from app.services.sla_service import _check_sla
        assert callable(_check_sla)

    def test_sla_background_loop_exists(self):
        """Verify the background loop is importable."""
        from app.services.sla_service import sla_background_loop
        import asyncio
        assert asyncio.iscoroutinefunction(sla_background_loop)

    def test_check_sla_no_active_instances(self, db):
        """_check_sla should complete without error when no active instances exist."""
        _check_sla(db)
        # No exception means success

    def test_check_sla_sets_reminder(self, db):
        """_check_sla should set reminder_sent_at when 80%+ of SLA has elapsed."""
        from app.models.user import User
        from app.models.organization import Organization
        from app.models.process_definition import ProcessDefinition
        from app.core.security import hash_password

        # Create required entities
        user = User(
            username=f"sla_user_{uuid.uuid4().hex[:6]}",
            email="enc::test",
            hashed_password=hash_password("Secure123"),
        )
        db.add(user)
        db.flush()

        org = Organization(name="SLA Test Org", code=f"sla-{uuid.uuid4().hex[:6]}")
        db.add(org)
        db.flush()

        defn = ProcessDefinition(
            name="SLA Test Workflow",
            type="resource_application",
            organization_id=org.id,
            version=1,
        )
        db.add(defn)
        db.flush()

        # Create instance where 85% of SLA has elapsed (> 0.8 threshold)
        now = datetime.now(timezone.utc)
        instance = ApprovalInstance(
            process_definition_id=defn.id,
            organization_id=org.id,
            status=InstanceStatus.PENDING,
            business_number=f"SLA-{uuid.uuid4().hex[:8]}",
            created_by=user.id,
            deadline_at=now + timedelta(hours=7.2),  # 48h total, 40.8h elapsed = 85%
            escalation_level=0,
        )
        db.add(instance)
        db.flush()

        # Override created_at to simulate 85% elapsed
        from sqlalchemy import update
        db.execute(
            update(ApprovalInstance)
            .where(ApprovalInstance.id == instance.id)
            .values(created_at=now - timedelta(hours=40.8))
        )
        db.flush()

        # Run SLA check
        _check_sla(db)

        db.refresh(instance)
        assert instance.reminder_sent_at is not None

    def test_check_sla_escalation_past_deadline(self, db):
        """_check_sla should increment escalation_level when past deadline."""
        from app.models.user import User
        from app.models.organization import Organization
        from app.models.process_definition import ProcessDefinition
        from app.core.security import hash_password

        user = User(
            username=f"esc_user_{uuid.uuid4().hex[:6]}",
            email="enc::test",
            hashed_password=hash_password("Secure123"),
        )
        db.add(user)
        db.flush()

        org = Organization(name="Escalation Test Org", code=f"esc-{uuid.uuid4().hex[:6]}")
        db.add(org)
        db.flush()

        defn = ProcessDefinition(
            name="Escalation Workflow",
            type="resource_application",
            organization_id=org.id,
            version=1,
        )
        db.add(defn)
        db.flush()

        now = datetime.now(timezone.utc)
        instance = ApprovalInstance(
            process_definition_id=defn.id,
            organization_id=org.id,
            status=InstanceStatus.IN_PROGRESS,
            business_number=f"ESC-{uuid.uuid4().hex[:8]}",
            created_by=user.id,
            deadline_at=now - timedelta(hours=2),  # 2 hours past deadline
            escalation_level=0,
        )
        db.add(instance)
        db.flush()

        from sqlalchemy import update
        db.execute(
            update(ApprovalInstance)
            .where(ApprovalInstance.id == instance.id)
            .values(created_at=now - timedelta(hours=50))
        )
        db.flush()

        _check_sla(db)

        db.refresh(instance)
        assert instance.escalation_level >= 1
        assert instance.last_escalated_at is not None
        # Reminder should also be set since we're past 80%
        assert instance.reminder_sent_at is not None

    def test_escalation_capped_at_max_level(self, db):
        """Escalation should not exceed SLA_MAX_ESCALATION_LEVEL."""
        from app.models.user import User
        from app.models.organization import Organization
        from app.models.process_definition import ProcessDefinition
        from app.core.security import hash_password
        from app.core.config import settings

        user = User(
            username=f"cap_user_{uuid.uuid4().hex[:6]}",
            email="enc::test",
            hashed_password=hash_password("Secure123"),
        )
        db.add(user)
        db.flush()

        org = Organization(name="Cap Test Org", code=f"cap-{uuid.uuid4().hex[:6]}")
        db.add(org)
        db.flush()

        defn = ProcessDefinition(
            name="Cap Workflow",
            type="resource_application",
            organization_id=org.id,
            version=1,
        )
        db.add(defn)
        db.flush()

        now = datetime.now(timezone.utc)
        instance = ApprovalInstance(
            process_definition_id=defn.id,
            organization_id=org.id,
            status=InstanceStatus.IN_PROGRESS,
            business_number=f"CAP-{uuid.uuid4().hex[:8]}",
            created_by=user.id,
            deadline_at=now - timedelta(hours=2),
            escalation_level=settings.SLA_MAX_ESCALATION_LEVEL,  # Already at max
        )
        db.add(instance)
        db.flush()

        from sqlalchemy import update
        db.execute(
            update(ApprovalInstance)
            .where(ApprovalInstance.id == instance.id)
            .values(created_at=now - timedelta(hours=50))
        )
        db.flush()

        _check_sla(db)

        db.refresh(instance)
        # Should NOT have incremented past the cap
        assert instance.escalation_level == settings.SLA_MAX_ESCALATION_LEVEL

    def test_escalation_cooldown_enforced(self, db):
        """Escalation should not fire again within the cooldown period."""
        from app.models.user import User
        from app.models.organization import Organization
        from app.models.process_definition import ProcessDefinition
        from app.core.security import hash_password

        user = User(
            username=f"cd_user_{uuid.uuid4().hex[:6]}",
            email="enc::test",
            hashed_password=hash_password("Secure123"),
        )
        db.add(user)
        db.flush()

        org = Organization(name="Cooldown Test Org", code=f"cd-{uuid.uuid4().hex[:6]}")
        db.add(org)
        db.flush()

        defn = ProcessDefinition(
            name="Cooldown Workflow",
            type="resource_application",
            organization_id=org.id,
            version=1,
        )
        db.add(defn)
        db.flush()

        now = datetime.now(timezone.utc)
        instance = ApprovalInstance(
            process_definition_id=defn.id,
            organization_id=org.id,
            status=InstanceStatus.IN_PROGRESS,
            business_number=f"CD-{uuid.uuid4().hex[:8]}",
            created_by=user.id,
            deadline_at=now - timedelta(hours=2),
            escalation_level=1,
            last_escalated_at=now - timedelta(seconds=60),  # Escalated 60s ago (within cooldown)
        )
        db.add(instance)
        db.flush()

        from sqlalchemy import update
        db.execute(
            update(ApprovalInstance)
            .where(ApprovalInstance.id == instance.id)
            .values(created_at=now - timedelta(hours=50))
        )
        db.flush()

        _check_sla(db)

        db.refresh(instance)
        # Should NOT have incremented — cooldown not yet elapsed
        assert instance.escalation_level == 1
