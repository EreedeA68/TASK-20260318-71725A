import uuid

from sqlalchemy import BigInteger, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import BaseModel


class AttachmentMetadata(BaseModel):
    __tablename__ = "attachment_metadata"

    file_name: Mapped[str] = mapped_column(String(500), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    file_type: Mapped[str] = mapped_column(String(255), nullable=False)
    file_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    # Workflow linkage (Phase 2)
    approval_instance_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("approval_instances.id", ondelete="SET NULL"),
        nullable=True,
    )
    process_node_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("process_nodes.id", ondelete="SET NULL"),
        nullable=True,
    )
    # Business ownership linkage — generic reference to a business record
    business_record_type: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )
    business_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint(
            "organization_id", "file_hash",
            name="uq_attachment_org_hash",
        ),
        Index("ix_attachment_metadata_org_id", "organization_id"),
        Index("ix_attachment_metadata_file_hash", "file_hash"),
        Index("ix_attachment_metadata_instance_id", "approval_instance_id"),
        Index("ix_attachment_metadata_business_record", "business_record_type", "business_record_id"),
    )
