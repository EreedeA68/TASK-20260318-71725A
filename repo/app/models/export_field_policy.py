import uuid

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import BaseModel


class ExportFieldPolicy(BaseModel):
    __tablename__ = "export_field_policies"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False)
    role_name: Mapped[str] = mapped_column(String(50), nullable=False)
    allowed_fields: Mapped[list] = mapped_column(JSON, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "organization_id", "entity_type", "role_name",
            name="uq_export_field_policy",
        ),
        Index("ix_export_field_policies_org_id", "organization_id"),
    )
