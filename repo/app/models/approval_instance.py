import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import BaseModel


class ApprovalInstance(BaseModel):
    __tablename__ = "approval_instances"

    process_definition_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("process_definitions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(50), default="pending", nullable=False
    )
    business_number: Mapped[str] = mapped_column(String(255), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    current_node_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("process_nodes.id", ondelete="SET NULL"),
        nullable=True,
    )
    context_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # SLA fields
    deadline_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reminder_sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    escalation_level: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_escalated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Idempotency key: hash of (business_number, organization_id, time_window)
    # Used as a DB-level uniqueness guard to prevent concurrent duplicate submissions
    idempotency_key: Mapped[str | None] = mapped_column(
        String(255), unique=True, nullable=True
    )

    # Relationships
    process_definition: Mapped["ProcessDefinition"] = relationship(
        "ProcessDefinition", back_populates="approval_instances"
    )
    current_node: Mapped["ProcessNode | None"] = relationship(
        "ProcessNode", foreign_keys=[current_node_id]
    )
    task_assignments: Mapped[list["TaskAssignment"]] = relationship(
        "TaskAssignment",
        back_populates="approval_instance",
        lazy="selectin",
        cascade="all, delete-orphan",
    )
    comments: Mapped[list["ApprovalComment"]] = relationship(
        "ApprovalComment",
        back_populates="approval_instance",
        lazy="noload",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'in_progress', 'approved', 'rejected')",
            name="ck_approval_instance_status",
        ),
        Index("ix_approval_instances_org_id", "organization_id"),
        Index("ix_approval_instances_status", "status"),
        Index("ix_approval_instances_business_number", "business_number"),
        Index("ix_approval_instances_deadline", "deadline_at"),
        Index("ix_approval_instances_created_by", "created_by"),
        Index("ix_approval_instances_idempotency_key", "idempotency_key"),
    )
