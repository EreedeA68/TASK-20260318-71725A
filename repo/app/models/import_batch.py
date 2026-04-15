import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import BaseModel


class ImportBatch(BaseModel):
    """Tracks data import batches with error writeback and lineage."""

    __tablename__ = "import_batches"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False)
    source_name: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(
        String(50), default="pending", nullable=False
    )  # pending, processing, completed, failed
    total_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    success_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    imported_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    error_summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    lineage_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Relationships
    detail_rows: Mapped[list["ImportBatchDetail"]] = relationship(
        "ImportBatchDetail",
        back_populates="batch",
        cascade="all, delete-orphan",
        lazy="noload",
    )

    __table_args__ = (
        Index("ix_import_batches_org_id", "organization_id"),
        Index("ix_import_batches_entity_type", "entity_type"),
        Index("ix_import_batches_status", "status"),
    )


class ImportBatchDetail(BaseModel):
    """Individual row-level detail within an import batch."""

    __tablename__ = "import_batch_details"

    batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("import_batches.id", ondelete="CASCADE"),
        nullable=False,
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(50), default="pending", nullable=False
    )  # pending, success, error
    source_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_entity_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    validation_error_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("validation_error_logs.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Relationships
    batch: Mapped["ImportBatch"] = relationship(
        "ImportBatch", back_populates="detail_rows"
    )

    __table_args__ = (
        Index("ix_import_batch_details_batch_id", "batch_id"),
        Index("ix_import_batch_details_status", "status"),
    )
