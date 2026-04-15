import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, String, Text, event, func
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.db.base import Base


class AuditLog(Base):
    """Immutable append-only audit log.

    Enforced at the ORM level: any attempt to update or delete an AuditLog
    row raises an error. For PostgreSQL deployments, a database-level trigger
    should also be installed as a defence-in-depth measure.
    """

    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    resource_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_audit_logs_user_id", "user_id"),
        Index("ix_audit_logs_org_id", "organization_id"),
        Index("ix_audit_logs_action", "action"),
        Index("ix_audit_logs_timestamp", "timestamp"),
    )


# ── ORM-level immutability enforcement ──

@event.listens_for(AuditLog, "before_update")
def _block_audit_log_update(mapper, connection, target):
    raise RuntimeError(
        "AuditLog rows are immutable and cannot be updated. "
        "Create a new audit entry instead."
    )


@event.listens_for(AuditLog, "before_delete")
def _block_audit_log_delete(mapper, connection, target):
    raise RuntimeError(
        "AuditLog rows are immutable and cannot be deleted."
    )
