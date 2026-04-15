from enum import Enum


class RoleType(str, Enum):
    ADMIN = "admin"
    REVIEWER = "reviewer"
    USER = "user"
    AUDITOR = "auditor"


class ProcessType(str, Enum):
    RESOURCE_APPLICATION = "resource_application"
    CREDIT_CHANGE = "credit_change"


class NodeType(str, Enum):
    START = "start"
    APPROVAL = "approval"
    CONDITION = "condition"
    END = "end"


class InstanceStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    APPROVED = "approved"
    REJECTED = "rejected"


class TaskStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ApprovalStrategy(str, Enum):
    ALL = "all"          # All assignees must approve
    MAJORITY = "majority"  # >50% must approve
    ANY = "any"          # Any single approval suffices


class ExportStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    DONE = "done"
    FAILED = "failed"


class ValidationRuleType(str, Enum):
    MISSING = "missing"
    DUPLICATE = "duplicate"
    RANGE = "range"
    CUSTOM = "custom"


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class MaskingLevel(str, Enum):
    NONE = "none"
    PARTIAL = "partial"
    FULL = "full"


class AuditAction(str, Enum):
    USER_REGISTER = "user.register"
    USER_LOGIN = "user.login"
    USER_LOGIN_FAILED = "user.login_failed"
    USER_LOGOUT = "user.logout"
    USER_LOCKED = "user.locked"
    ORG_CREATE = "org.create"
    ORG_JOIN = "org.join"
    ROLE_ASSIGN = "role.assign"
    ROLE_REVOKE = "role.revoke"
    PERMISSION_ASSIGN = "permission.assign"
    PERMISSION_REVOKE = "permission.revoke"
    # Workflow audit actions
    WORKFLOW_DEFINITION_CREATE = "workflow.definition.create"
    WORKFLOW_INSTANCE_CREATE = "workflow.instance.create"
    WORKFLOW_NODE_TRANSITION = "workflow.node.transition"
    WORKFLOW_TASK_APPROVE = "workflow.task.approve"
    WORKFLOW_TASK_REJECT = "workflow.task.reject"
    WORKFLOW_INSTANCE_COMPLETE = "workflow.instance.complete"
    WORKFLOW_SLA_REMINDER = "workflow.sla.reminder"
    WORKFLOW_SLA_ESCALATION = "workflow.sla.escalation"
    WORKFLOW_COMMENT_ADD = "workflow.comment.add"
    # Phase 3 — Governance & Analytics audit actions
    EXPORT_REQUESTED = "export.requested"
    EXPORT_COMPLETED = "export.completed"
    EXPORT_FAILED = "export.failed"
    METRICS_SNAPSHOT = "metrics.snapshot"
    VALIDATION_RUN = "validation.run"
    VERSION_SNAPSHOT = "version.snapshot"
    VERSION_ROLLBACK = "version.rollback"
    FILE_ACCESS = "file.access"
    FILE_UPLOAD_VALIDATED = "file.upload.validated"
    FILE_UPLOAD_REJECTED = "file.upload.rejected"
    # Password recovery
    PASSWORD_RESET_REQUESTED = "password.reset.requested"
    PASSWORD_RESET_COMPLETED = "password.reset.completed"
    PASSWORD_RESET_FAILED = "password.reset.failed"
    # Backup / Archive
    BACKUP_COMPLETED = "backup.completed"
    BACKUP_FAILED = "backup.failed"
    ARCHIVE_RETENTION_ENFORCED = "archive.retention.enforced"
    # File upload
    FILE_UPLOADED = "file.uploaded"
    # Data dictionary
    DATA_DICTIONARY_CREATE = "data_dictionary.create"
    DATA_DICTIONARY_UPDATE = "data_dictionary.update"
    # Import batch
    IMPORT_BATCH_CREATE = "import_batch.create"
    IMPORT_BATCH_COMPLETE = "import_batch.complete"
    # Validation / Export config mutations
    VALIDATION_RULE_CREATE = "validation.rule.create"
    EXPORT_FIELD_POLICY_CREATE = "export.field_policy.create"
    EXPORT_FIELD_POLICY_UPDATE = "export.field_policy.update"
    # Operational search domain
    PATIENT_CREATE = "patient.create"
    DOCTOR_CREATE = "doctor.create"
    APPOINTMENT_CREATE = "appointment.create"
    EXPENSE_CREATE = "expense.create"


# Default permissions seeded per role
DEFAULT_ROLE_PERMISSIONS: dict[str, list[str]] = {
    RoleType.ADMIN: [
        "user:create", "user:read", "user:update", "user:delete",
        "org:create", "org:read", "org:update", "org:delete",
        "role:create", "role:read", "role:update", "role:delete",
        "role:assign", "role:revoke",
        "audit:read",
        "attachment:create", "attachment:read", "attachment:delete",
        "workflow:create", "workflow:read", "workflow:update", "workflow:delete",
        "workflow:approve", "workflow:assign",
        # Phase 3 — Governance
        "export:create", "export:read",
        "metrics:create", "metrics:read",
        "validation:create", "validation:read",
        "version:create", "version:read", "version:rollback",
        # Operational search domain
        "patient:create", "patient:read",
        "doctor:create", "doctor:read",
        "appointment:create", "appointment:read",
        "expense:create", "expense:read",
    ],
    RoleType.REVIEWER: [
        "user:read",
        "org:read",
        "role:read",
        "audit:read",
        "attachment:read",
        "workflow:read", "workflow:approve",
        "export:read",
        "metrics:read",
        "validation:read",
        "version:read",
        # Operational search — read only
        "patient:read",
        "doctor:read",
        "appointment:read",
        "expense:read",
    ],
    RoleType.USER: [
        "user:read",
        "org:read",
        "attachment:create", "attachment:read",
        "workflow:create", "workflow:read",
        "metrics:read",
        # Operational search — create + read
        "patient:create", "patient:read",
        "doctor:read",
        "appointment:create", "appointment:read",
        "expense:create", "expense:read",
    ],
    RoleType.AUDITOR: [
        "user:read",
        "org:read",
        "role:read",
        "audit:read",
        "workflow:read",
        "export:read",
        "metrics:read",
        "validation:read",
        "version:read",
        # Operational search — read only
        "patient:read",
        "doctor:read",
        "appointment:read",
        "expense:read",
    ],
}
