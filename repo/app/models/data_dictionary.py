import uuid

from sqlalchemy import Boolean, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import BaseModel


class DataDictionary(BaseModel):
    """Central data dictionary for governance.

    Each entry defines a field/term within an entity type, capturing its
    semantic meaning, data type, validation constraints, and ownership.
    Used for governance auditing and validation rule management.
    """

    __tablename__ = "data_dictionary"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False)
    field_name: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    data_type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # string, integer, float, date, datetime, boolean, uuid, json
    is_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_sensitive: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    validation_rules: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    allowed_values: Mapped[list | None] = mapped_column(JSON, nullable=True)
    default_value: Mapped[str | None] = mapped_column(String(500), nullable=True)
    owner: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "organization_id", "entity_type", "field_name",
            name="uq_data_dict_org_entity_field",
        ),
        Index("ix_data_dictionary_org_id", "organization_id"),
        Index("ix_data_dictionary_entity_type", "entity_type"),
    )
