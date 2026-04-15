import uuid

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import BaseModel


class ProcessDefinition(BaseModel):
    __tablename__ = "process_definitions"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Relationships
    nodes: Mapped[list["ProcessNode"]] = relationship(
        "ProcessNode",
        back_populates="process_definition",
        lazy="selectin",
        cascade="all, delete-orphan",
    )
    approval_instances: Mapped[list["ApprovalInstance"]] = relationship(
        "ApprovalInstance",
        back_populates="process_definition",
        lazy="noload",
    )

    __table_args__ = (
        UniqueConstraint(
            "organization_id", "name", "version",
            name="uq_process_def_org_name_version",
        ),
        Index("ix_process_definitions_org_id", "organization_id"),
        Index("ix_process_definitions_type", "type"),
    )
