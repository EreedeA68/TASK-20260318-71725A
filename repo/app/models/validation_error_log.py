import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ValidationErrorLog(Base):
    """Log of data validation errors.

    Resolution is tracked via separate ValidationResolution records.
    The is_resolved flag is a denormalized convenience field.
    """

    __tablename__ = "validation_error_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False)
    record_id: Mapped[str] = mapped_column(String(255), nullable=False)
    rule_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("validation_rules.id", ondelete="SET NULL"),
        nullable=True,
    )
    error_type: Mapped[str] = mapped_column(String(50), nullable=False)
    error_details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    is_resolved: Mapped[bool] = mapped_column(default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_validation_error_logs_org_id", "organization_id"),
        Index("ix_validation_error_logs_entity_type", "entity_type"),
        Index("ix_validation_error_logs_record_id", "record_id"),
        Index("ix_validation_error_logs_resolved", "is_resolved"),
    )
